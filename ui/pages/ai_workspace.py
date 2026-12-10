"""
ui/pages/ai_workspace.py — AI-First Conversational Investment Workspace

Features:
  - Centered conversational research assistant ('What would you like to analyze?')
  - Compact portfolio hero summary bar (Value, Expected Return, Dollar Gain, Volatility)
  - Bounded natural-language workflow router supporting inline interactive execution
    with human confirmation for withdrawals, contributions, single-security trades,
    interest-rate/market stress shocks, combined corporate + portfolio briefings,
    guided comprehensive portfolio analysis, executive reports, and grounded Q&A.
  - Strict preservation of financial safeguards, human-confirmation gates, and stale detection.
"""

from __future__ import annotations

import html
from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st

from ai.client import DEFAULT_MODEL, get_ai_config
from ai.corporate_analyst import generate_corporate_research
from ai.portfolio_analyst import answer_portfolio_question
from ai.report_generator import generate_executive_report
from ai.risk_analyst import generate_stress_analysis
from ai.trade_analyst import generate_trade_analysis
from ai.workflow_router import detect_analytical_workflow_route
from core.corporate_dcf import value_company
from core.mandate_engine import evaluate_mandate
from core.models import ScenarioDefinition
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.scenario_bridge import run_corporate_to_portfolio_stress
from core.trade_simulator import simulate_trade
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, UNIVERSE

DCF_ELIGIBLE_TICKERS = {t for t, m in UNIVERSE.items() if m.capabilities.dcf_valuation}
from ui.analysis_flows import (
    execute_portfolio_guided_analysis,
    render_guided_configuration_panel,
    render_progress_status_panel,
)
from ui.briefing import render_portfolio_briefing
from ui.cashflow_panel import render_cashflow_panel
from ui.charts import (
    chart_asset_class_allocation,
    chart_before_after_weights,
    chart_historical_performance,
    chart_portfolio_allocation,
    chart_stress_impacts,
)
from ui.components import (
    render_ai_status_header,
    render_before_after_comparison,
    render_kpi_row,
    render_mandate_table,
    render_manual_protocol_fallback,
    render_refusal_panel,
    render_safe_md,
)
from ui.formatting import fmt_currency, fmt_pct, fmt_shares
from ui.state import get_active_signature, is_guided_bundle_stale, set_active_portfolio


SUGGESTED_CARDS = [
    {
        "title": "Analyze my portfolio",
        "desc": "Performance and allocation",
        "prompt": "Analyze my portfolio performance, risk, and restrictions",
    },
    {
        "title": "Simulate a transaction",
        "desc": "Buy, sell or withdraw",
        "prompt": "What happens if I withdraw $250,000?",
    },
    {
        "title": "Stress-test my portfolio",
        "desc": "Understand downside risk",
        "prompt": "What happens if interest rates increase by 100 basis points?",
    },
    {
        "title": "Research a stock",
        "desc": "Valuation and recent news",
        "prompt": "Analyze IREN's valuation and its impact on my portfolio.",
    },
    {
        "title": "Improve my portfolio",
        "desc": "Identify risks and restrictions",
        "prompt": "Why is IREN contributing so much portfolio risk?",
    },
    {
        "title": "Generate a report",
        "desc": "Complete financial briefing",
        "prompt": "Generate a complete executive portfolio report.",
    },
]

SAMPLE_PROMPTS = [
    ("Withdraw $250k", "What happens if I withdraw $250,000?"),
    ("Add $100k", "What if I add $100,000?"),
    ("Sell $50k Apple", "What happens if I sell $50,000 of Apple?"),
    ("Rates +100 bps", "What happens if interest rates increase by 100 basis points?"),
    ("Why IREN risk?", "Why is IREN contributing so much portfolio risk?"),
    ("IREN + Portfolio", "Analyze IREN's valuation and its impact on my portfolio."),
]


def _apply_prompt_shortcut(prompt_text: str) -> None:
    """Safely populate the prompt input before widget instantiation without auto-executing."""
    st.session_state["ws_question_box"] = prompt_text


def _render_portfolio_intelligence_alerts(analytics: Dict[str, Any], mandate: Dict[str, Any]) -> None:
    """Surface real concentration & mandate alerts deterministically."""
    risk_c = analytics.get("risk_contributions_pct", {})
    weights = analytics.get("weights", {})
    alerts = []

    for t, risk_pct in risk_c.items():
        w_pct = weights.get(t, 0.0) * 100.0
        if risk_pct >= 25.0 and w_pct > 0:
            alerts.append(
                (
                    "warn",
                    f"Concentration risk: {t} represents {w_pct:.1f}% of capital but contributes {risk_pct:.2f}% of modeled portfolio variance.",
                )
            )
    for breach in mandate.get("mandatory_failures", []):
        alerts.append(("fail", f"Investment restriction breach: {breach}"))

    if alerts:
        st.markdown('<div class="pi-section-label">Portfolio Intelligence Alerts</div>', unsafe_allow_html=True)
        for tone, msg in alerts:
            if tone == "fail":
                st.error(msg)
            else:
                st.warning(msg)


def _execute_ask_qa(portfolio, question: str) -> None:
    """Run grounded Ask Your Portfolio Q&A and push into session thread."""
    st.session_state["ai_in_flight"] = True
    try:
        with st.spinner("Analyzing active portfolio and deterministic engine metrics..."):
            res = answer_portfolio_question(portfolio, question)
        hist = list(st.session_state.get("assistant_history", []))
        hist.insert(0, {"question": question, "result": res})
        st.session_state["assistant_history"] = hist[:6]
    finally:
        st.session_state["ai_in_flight"] = False


def _route_user_request(query: str, portfolio) -> None:
    """Classify NL query into inline guided workflows or immediate conversational Q&A."""
    q = (query or "").strip()
    if not q:
        return
    route_info = detect_analytical_workflow_route(q, portfolio, allow_llm_fallback=True)
    route = route_info["route"]
    st.session_state["last_routed_info"] = route_info

    if route in ("WITHDRAWAL_SIM", "CONTRIBUTION_SIM"):
        st.session_state["active_inline_workflow"] = {
            "route": route,
            "query": q,
            "intent": route_info.get("cashflow_intent") or {},
        }
        st.session_state["last_cashflow_impact"] = None
        st.session_state["last_withdrawal_sens"] = None
        st.rerun()

    elif route == "TRADE_SIMULATION":
        intent = route_info.get("trade_intent") or {}
        st.session_state["pending_workflow_intent"] = intent
        st.session_state["active_inline_workflow"] = {
            "route": "TRADE_SIMULATION",
            "query": q,
            "intent": intent,
        }
        st.session_state["routed_trade_simulation"] = None
        st.rerun()

    elif route == "STRESS_SIM":
        intent = route_info.get("stress_intent") or {}
        st.session_state["active_inline_workflow"] = {
            "route": "STRESS_SIM",
            "query": q,
            "intent": intent,
        }
        st.rerun()

    elif route == "CORPORATE_AND_PORTFOLIO":
        st.session_state["active_inline_workflow"] = {
            "route": "CORPORATE_AND_PORTFOLIO",
            "query": q,
            "ticker": route_info.get("ticker") or "IREN",
        }
        st.rerun()

    elif route == "EXECUTIVE_REPORT":
        st.session_state["active_inline_workflow"] = {
            "route": "EXECUTIVE_REPORT",
            "query": q,
        }
        st.rerun()

    elif route == "COMPREHENSIVE_PORTFOLIO":
        st.session_state["active_inline_workflow"] = None
        st.session_state["guided_portfolio_active"] = True
        st.session_state["guided_prefill_query"] = q
        st.rerun()

    elif route == "CORPORATE_RESEARCH":
        if route_info.get("ticker"):
            st.session_state["research_selected_ticker"] = route_info["ticker"]
        st.session_state["research_prefill_query"] = q
        st.session_state["nav_section"] = "Investment Research"
        st.rerun()

    elif route == "RISK_ANALYSIS":
        st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
        if route_info.get("ticker"):
            st.session_state["dl_stress_ticker"] = route_info["ticker"]
        st.session_state["nav_section"] = "Decision Lab"
        st.rerun()

    else:
        _execute_ask_qa(portfolio, q)
        st.rerun()


def _render_inline_trade_workflow(portfolio, analytics: Dict[str, Any], wf: Dict[str, Any]) -> None:
    """Inline bounded trade clarification, human confirmation, deterministic simulation & AI analysis."""
    intent = wf.get("intent") or {}
    held = [h.ticker for h in portfolio.holdings if h.quantity > 0]
    st.markdown('<div class="pi-section-label">Guided Transaction Simulation (Requires Confirmation)</div>', unsafe_allow_html=True)

    with st.container(border=True):
        if intent.get("clarification_needed") and intent.get("clarification_question"):
            st.info(f"**Clarification required:** {intent['clarification_question']}")
        else:
            st.caption(f"Parsed request: \"{wf.get('query', '')}\"")

        act_opts = ["BUY", "INCREASE", "SELL", "REDUCE"]
        pref_act = intent.get("action") if intent.get("action") in act_opts else "BUY"
        pref_tk = intent.get("ticker") if intent.get("ticker") in ALL_MARKET_TICKERS else "IREN"

        c1, c2, c3, c4 = st.columns([0.9, 1.0, 1.0, 1.1])
        with c1:
            action = st.selectbox("Action", options=act_opts, index=act_opts.index(pref_act), key="ws_tr_action")
        with c2:
            ticker = st.selectbox("Security", options=ALL_MARKET_TICKERS, index=ALL_MARKET_TICKERS.index(pref_tk), key="ws_tr_ticker")
        with c3:
            amt_mode = st.selectbox("Mode", options=["dollars", "shares"], index=0 if intent.get("amount_mode") != "shares" else 1, key="ws_tr_mode")
        with c4:
            amt_val = st.number_input(
                "Amount ($ or shares)",
                min_value=1.0,
                max_value=50_000_000.0,
                value=float(intent.get("amount") or 50_000.0),
                step=5_000.0 if amt_mode == "dollars" else 10.0,
                key="ws_tr_amt",
            )

        funding_source = "PROCEEDS_TO_CASH"
        funding_ticker: Optional[str] = None
        if action in ("BUY", "INCREASE"):
            f1, f2 = st.columns(2)
            with f1:
                src_opts = ["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"]
                pref_src = intent.get("funding_source")
                if pref_src == "SELL_EXISTING":
                    pref_src = "SELL_HOLDING"
                idx_s = src_opts.index(pref_src) if pref_src in src_opts else 0
                funding_source = st.selectbox(
                    "Funding Source",
                    options=src_opts,
                    index=idx_s,
                    format_func=lambda s: {
                        "CASH": "Use Available Cash",
                        "SELL_HOLDING": "Sell Existing Holding (Rotate)",
                        "NEW_CONTRIBUTION": "New Cash Contribution",
                    }[s],
                    key="ws_tr_fund_src",
                )
            with f2:
                if funding_source == "SELL_HOLDING":
                    sell_choices = [t for t in held if t != ticker] or ["No distinct holding"]
                    pref_ftk = intent.get("funding_ticker")
                    idx_f = sell_choices.index(pref_ftk) if pref_ftk in sell_choices else 0
                    funding_ticker = st.selectbox("Holding to Sell", options=sell_choices, index=idx_f, key="ws_tr_fund_tk")
        else:
            st.caption("Proceeds from selling/reducing a holding remain in Portfolio Cash (use Withdrawal if removing external cash).")

        b1, b2, b3 = st.columns([1.4, 1.0, 1.1])
        with b1:
            confirm_run = st.button("Confirm & Simulate Trade + Explain", type="primary", key="ws_tr_confirm_btn", use_container_width=True, disabled=bool(st.session_state.get("ai_in_flight", False)))
        with b2:
            run_det = st.button("Simulate Only (No AI)", key="ws_tr_det_btn", use_container_width=True)
        with b3:
            if st.button("Full Controls in Decision Lab", key="ws_tr_dl_btn", use_container_width=True):
                st.session_state["decision_lab_workflow"] = "Simulate a trade"
                st.session_state["nav_section"] = "Decision Lab"
                st.rerun()

        if confirm_run or run_det:
            try:
                if action in ("BUY", "INCREASE") and funding_source == "SELL_HOLDING" and (not held or funding_ticker == "No distinct holding"):
                    raise ValueError("No distinct existing holding available to sell.")
                impact = simulate_trade(
                    portfolio=portfolio,
                    action=action,
                    ticker=ticker,
                    amount=float(amt_val),
                    amount_mode=amt_mode,
                    funding_source=funding_source,
                    funding_ticker=funding_ticker,
                )
                st.session_state["routed_trade_simulation"] = impact
                st.session_state["last_trade_impact"] = impact
                if confirm_run and get_ai_config()["api_key_configured"]:
                    st.session_state["ai_in_flight"] = True
                    try:
                        with st.spinner("Running AI Trade Analyst on deterministic before/after metrics..."):
                            st.session_state["ai_results"]["trade_analysis"] = generate_trade_analysis(impact, active_portfolio=portfolio)
                    finally:
                        st.session_state["ai_in_flight"] = False
            except Exception as exc:
                st.error(f"Trade simulation rejected: {exc}")

    imp = st.session_state.get("routed_trade_simulation") or st.session_state.get("last_trade_impact")
    if imp is not None and imp.pre_portfolio.portfolio_id == portfolio.portfolio_id:
        pre_f = imp.pre_analytics["modeled_forward"]
        post_f = imp.post_analytics["modeled_forward"]
        dl = imp.deltas
        render_before_after_comparison(
            [
                {"Metric": "Total Value ($)", "Before": fmt_currency(imp.pre_analytics["total_value"], 2), "After": fmt_currency(imp.post_analytics["total_value"], 2), "Change": fmt_currency(dl["total_value_usd"], 2)},
                {"Metric": "Cash Balance ($)", "Before": fmt_currency(imp.pre_analytics["cash_balance"], 2), "After": fmt_currency(imp.post_analytics["cash_balance"], 2), "Change": fmt_currency(imp.post_analytics["cash_balance"] - imp.pre_analytics["cash_balance"], 2)},
                {"Metric": "Expected Net Return (%)", "Before": fmt_pct(pre_f["net_expected_return_pct"]), "After": fmt_pct(post_f["net_expected_return_pct"]), "Change": f"{dl['net_expected_return_pp']:+.2f} pp"},
                {"Metric": "Expected Annual Gain ($/yr)", "Before": fmt_currency(pre_f["expected_annual_dollar_gain"], 0), "After": fmt_currency(post_f["expected_annual_dollar_gain"], 0), "Change": fmt_currency(dl["expected_annual_dollar_gain_usd"], 0, signed=True)},
                {"Metric": "Volatility (%)", "Before": fmt_pct(pre_f["annualized_volatility_pct"]), "After": fmt_pct(post_f["annualized_volatility_pct"]), "Change": f"{dl['volatility_pp']:+.2f} pp"},
                {"Metric": "Forward Sharpe Ratio", "Before": f"{pre_f['forward_sharpe_ratio']:.3f}", "After": f"{post_f['forward_sharpe_ratio']:.3f}", "Change": f"{dl['forward_sharpe_delta']:+.3f}"},
            ],
            title=f"Simulated {imp.action} {imp.ticker} ({fmt_currency(imp.executed_dollars, 0)} | Tx Fee {fmt_currency(imp.transaction_cost_usd, 2)})",
        )
        c_ch, c_val = st.columns([1.2, 1.0])
        with c_ch:
            st.plotly_chart(chart_before_after_weights(imp.pre_analytics, imp.post_analytics), use_container_width=True)
        with c_val:
            st.markdown("**Post-Trade Corporate Valuation & Mandate**")
            val_res = value_company(imp.ticker, as_of_date=portfolio.as_of_date)
            if val_res.dcf_supported:
                st.caption(
                    f"{imp.ticker} Intrinsic Value: ${val_res.fcff_base_per_share:,.2f} vs. Market Price ${val_res.market_price:,.2f} "
                    f"({val_res.dcf_upside_downside_pct:+.2f}% intrinsic gap)."
                )
            else:
                st.caption(f"{imp.ticker}: {val_res.refusal_reason or 'Corporate DCF unavailable'}")
            render_mandate_table(imp.post_mandate)

        ai_tr = st.session_state.get("ai_results", {}).get("trade_analysis")
        if ai_tr:
            with st.container(border=True):
                render_ai_status_header(ai_tr, is_stale=(ai_tr.get("portfolio_signature") != get_active_signature()))
                parsed = ai_tr["envelope"].parsed_json if ai_tr.get("envelope") else None
                if parsed:
                    render_safe_md(f"**Plain-English Summary:** {parsed.get('beginner_summary', '')}")
                    render_safe_md(f"**Institutional Interpretation:** {parsed.get('professional_analysis', '')}")
                    render_safe_md(f"**Mandate & Risk Tradeoff:** {parsed.get('mandate_and_risk_tradeoff', '')}")
                else:
                    render_manual_protocol_fallback(ai_tr, "ws_trade_fallback")

        with st.expander("Apply Trade to Active Portfolio (Requires Explicit Confirmation)", expanded=False):
            st.warning("This simulated transaction has NOT changed your active portfolio yet.")
            ok_apply = st.checkbox("I explicitly confirm applying this simulated trade to my active portfolio.", key="ws_tr_apply_chk")
            if st.button("Apply Trade to Active Portfolio", key="ws_tr_apply_btn", disabled=not ok_apply):
                set_active_portfolio(imp.post_portfolio)
                st.success("Applied simulated trade to the active portfolio.")
                st.rerun()


def _render_inline_stress_workflow(portfolio, wf: Dict[str, Any]) -> None:
    """Inline confirmation & deterministic execution for macro/rate stress shocks like '+100 bps'."""
    intent = wf.get("intent") or {}
    st.markdown('<div class="pi-section-label">Guided Macro & Corporate Stress Simulation</div>', unsafe_allow_html=True)

    with st.container(border=True):
        st.caption(f"Parsed request: \"{wf.get('query', '')}\"")
        c1, c2, c3 = st.columns(3)
        with c1:
            pref_tk = intent.get("target_ticker") if intent.get("target_ticker") in DCF_ELIGIBLE_TICKERS else "IREN"
            anchor_tk = st.selectbox("Corporate DCF Anchor", options=ALL_MARKET_TICKERS, index=ALL_MARKET_TICKERS.index(pref_tk), key="ws_st_tk")
        with c2:
            dgs10_bps = st.number_input("10Y Treasury Shift (bps)", -300, 500, int(intent.get("dgs10_shift_bps") or 100), 25, key="ws_st_bps")
        with c3:
            eq_shock = st.number_input("Broad Equity Shock (%)", -40.0, 25.0, float((intent.get("equity_market_shock_pct") or 0.0) * 100.0), 1.0, key="ws_st_eq")

        b1, b2, b3 = st.columns([1.4, 1.0, 1.1])
        with b1:
            run_full = st.button("Confirm & Run Stress Test + AI Explain", type="primary", key="ws_st_run_btn", use_container_width=True, disabled=bool(st.session_state.get("ai_in_flight", False)))
        with b2:
            run_det = st.button("Run Deterministic Stress Only", key="ws_st_det_btn", use_container_width=True)
        with b3:
            if st.button("Open Full Decision Lab", key="ws_st_dl_btn", use_container_width=True):
                st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
                st.session_state["nav_section"] = "Decision Lab"
                st.rerun()

        if run_full or run_det:
            scen = ScenarioDefinition(
                scenario_id="SC-WS-INLINE",
                label=f"Rate/Market Stress ({anchor_tk}: DGS10 {dgs10_bps:+d} bps, Eq {eq_shock:+.1f}%)",
                target_ticker=anchor_tk,
                dgs10_shift_bps=int(dgs10_bps),
                equity_market_shock_pct=float(eq_shock) / 100.0,
            )
            res = run_corporate_to_portfolio_stress(portfolio, scen)
            st.session_state["last_stress_scenario"] = scen
            st.session_state["last_stress_result"] = res
            if run_full and get_ai_config()["api_key_configured"]:
                st.session_state["ai_in_flight"] = True
                try:
                    with st.spinner("Generating validated AI stress analysis..."):
                        st.session_state["ai_results"]["stress_analysis"] = generate_stress_analysis(portfolio, scen, res)
                finally:
                    st.session_state["ai_in_flight"] = False

    sr = st.session_state.get("last_stress_result")
    if sr is not None:
        if not sr.get("corporate_validation_passed", True):
            render_refusal_panel(
                "Corporate Validation Refusal Propagated",
                sr.get("portfolio_impact_reason") or "Corporate cash/liquidity check failed; portfolio stress impact is UNAVAILABLE.",
            )
        else:
            render_kpi_row(
                [
                    {"label": "Pre-Stress Value", "value": fmt_currency(sr["pre_total_value"], 0), "sub": "Active portfolio", "tone": "muted"},
                    {"label": "Post-Stress Value", "value": fmt_currency(sr["post_total_value"], 0), "sub": f"Change: {fmt_currency(sr['portfolio_dollar_impact'], 0)}", "tone": "warn"},
                    {"label": "Portfolio Shock (%)", "value": f"{sr['portfolio_pct_impact']:+.2f}%", "sub": "Combined bond & equity channel", "tone": "fail" if sr["portfolio_pct_impact"] < 0 else "pass"},
                    {"label": "Stress Mandate", "value": sr["post_mandate"]["overall_verdict"], "sub": "Policy check under shock", "tone": "fail" if not sr["post_mandate"]["mandatory_compliant"] else "pass"},
                ]
            )
            st.plotly_chart(chart_stress_impacts(sr), use_container_width=True)
        ai_st = st.session_state.get("ai_results", {}).get("stress_analysis")
        if ai_st:
            with st.container(border=True):
                render_ai_status_header(ai_st, is_stale=(ai_st.get("portfolio_signature") != get_active_signature()))
                parsed = ai_st["envelope"].parsed_json if ai_st.get("envelope") else None
                if parsed:
                    render_safe_md(f"**Plain-English Takeaway:** {parsed.get('beginner_takeaway', '')}")
                    render_safe_md(f"**Transmission & Rate Sensitivity:** {parsed.get('interest_rate_sensitivity', '')} {parsed.get('corporate_to_portfolio_transmission', '')}")
                else:
                    render_manual_protocol_fallback(ai_st, "ws_stress_fallback")


def _render_inline_corp_portfolio(portfolio, analytics: Dict[str, Any], wf: Dict[str, Any]) -> None:
    """Combined Corporate Valuation + Active Portfolio Exposure briefing inline."""
    tk = str(wf.get("ticker") or "IREN").upper()
    st.markdown(f'<div class="pi-section-label">{tk} Valuation & Portfolio Impact Briefing</div>', unsafe_allow_html=True)
    val_res = value_company(tk, as_of_date=portfolio.as_of_date)
    held_pos = next((p for p in analytics["positions"] if p["ticker"] == tk), None)
    risk_share = float(analytics["risk_contributions_pct"].get(tk, 0.0))

    render_kpi_row(
        [
            {
                "label": f"{tk} Reference Market Price",
                "value": fmt_currency(val_res.market_price, 2) if val_res.market_price else "N/A",
                "sub": f"Cutoff {portfolio.as_of_date}",
                "tone": "muted",
            },
            {
                "label": "FCFF Intrinsic Value",
                "value": fmt_currency(val_res.fcff_base_per_share, 2) if val_res.dcf_supported else "UNAVAILABLE",
                "sub": (
                    f"Intrinsic gap: {val_res.dcf_upside_downside_pct:+.2f}%"
                    if val_res.dcf_supported and val_res.dcf_upside_downside_pct is not None
                    else (val_res.refusal_reason or "DCF unsupported")
                ),
                "tone": "info" if val_res.dcf_supported else "warn",
            },
            {
                "label": "FCFE Reference Value",
                "value": fmt_currency(val_res.fcfe_base_per_share, 2) if val_res.dcf_supported else "UNAVAILABLE",
                "sub": (
                    f"FCFE gap: {val_res.fcfe_upside_downside_pct:+.2f}%"
                    if val_res.dcf_supported and val_res.fcfe_upside_downside_pct is not None
                    else "Equity cash flow view"
                ),
                "tone": "muted",
            },
            {
                "label": "Active Portfolio Impact",
                "value": f"{held_pos['weight_pct']:.2f}% weight" if held_pos else "0.00% (Not Held)",
                "sub": f"Variance share: {risk_share:.2f}% | Value: {fmt_currency(held_pos['market_value'] if held_pos else 0.0, 0)}",
                "tone": "warn" if risk_share >= 25.0 else "pass",
            },
        ]
    )

    b1, b2, b3 = st.columns([1.4, 1.1, 1.1])
    with b1:
        run_corp_ai = st.button(f"Run AI 10-K & Portfolio Analysis for {tk}", type="primary", key=f"ws_cp_ai_{tk}", use_container_width=True, disabled=bool(st.session_state.get("ai_in_flight", False)))
    with b2:
        if st.button(f"Open {tk} in Investment Research", key=f"ws_cp_res_{tk}", use_container_width=True):
            st.session_state["research_selected_ticker"] = tk
            st.session_state["nav_section"] = "Investment Research"
            st.rerun()
    with b3:
        if st.button(f"Stress-Test {tk} in Decision Lab", key=f"ws_cp_dl_{tk}", use_container_width=True):
            st.session_state["dl_stress_ticker"] = tk
            st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
            st.session_state["nav_section"] = "Decision Lab"
            st.rerun()

    if run_corp_ai:
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner(f"Analyzing {tk} SEC 10-K filings & portfolio connection..."):
                st.session_state["ai_results"][f"corporate_research_{tk}"] = generate_corporate_research(tk, portfolio=portfolio)
        finally:
            st.session_state["ai_in_flight"] = False

    ai_cr = st.session_state.get("ai_results", {}).get(f"corporate_research_{tk}")
    if ai_cr:
        with st.container(border=True):
            render_ai_status_header(ai_cr, is_stale=(ai_cr.get("portfolio_signature") != get_active_signature()))
            parsed = ai_cr["envelope"].parsed_json if ai_cr.get("envelope") else None
            if parsed:
                render_safe_md(f"**Business Model & Drivers:** {parsed.get('business_model_and_drivers', '')}")
                render_safe_md(f"**CapEx, Liquidity & Competition:** {parsed.get('capex_liquidity_and_competition', '')}")
                render_safe_md(f"**Disclosure vs. Assumption Distinction:** {parsed.get('disclosure_vs_assumption_distinction', '')}")
            else:
                render_manual_protocol_fallback(ai_cr, f"ws_cr_fb_{tk}")


def _render_inline_exec_report(portfolio) -> None:
    """Trigger/display complete Executive Portfolio Report inline cleanly."""
    st.markdown('<div class="pi-section-label">Executive Portfolio Report</div>', unsafe_allow_html=True)
    b1, b2 = st.columns([1.4, 1.0])
    with b1:
        gen_btn = st.button("Generate Complete Executive Report", type="primary", key="ws_exec_gen_btn", use_container_width=True, disabled=bool(st.session_state.get("ai_in_flight", False)))
    with b2:
        if st.button("Open Full Reports & PDF Export", key="ws_exec_open_btn", use_container_width=True):
            st.session_state["nav_section"] = "Reports"
            st.rerun()

    if gen_btn:
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Generating 12-section institutional Executive Report..."):
                st.session_state["ai_results"]["executive_report"] = generate_executive_report(
                    portfolio=portfolio,
                    trade_impact=st.session_state.get("last_trade_impact"),
                    stress_scenario=st.session_state.get("last_stress_scenario"),
                    stress_result=st.session_state.get("last_stress_result"),
                )
        finally:
            st.session_state["ai_in_flight"] = False

    rep = st.session_state.get("ai_results", {}).get("executive_report")
    if rep:
        with st.container(border=True):
            render_ai_status_header(rep, is_stale=(rep.get("portfolio_signature") != get_active_signature()))
            parsed = rep["envelope"].parsed_json if rep.get("envelope") else None
            if parsed:
                render_safe_md(f"**Executive Summary:** {parsed.get('beginner_executive_summary', '')}")
                render_safe_md(f"**Action Posture:** {parsed.get('investment_action_assessment', '')} | **System Readiness:** {parsed.get('system_readiness_assessment', '')}")
                md_text = parsed.get("report_markdown", "")
                st.download_button(
                    "Download Markdown (.md)",
                    data=md_text.encode("utf-8"),
                    file_name=f"{portfolio.portfolio_id}_executive_report.md",
                    mime="text/markdown",
                    key="ws_exec_dl_md",
                )
            else:
                render_manual_protocol_fallback(rep, "ws_exec_fb")


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    mandate = evaluate_mandate(portfolio, analytics)
    fwd = analytics["modeled_forward"]

    # --- Top Identity & Compact AI Status ---
    top_l, top_r = st.columns([3.0, 1.0])
    with top_l:
        st.markdown(
            """
            <div style="display:flex;align-items:center;gap:0.65rem;margin-bottom:0.15rem;">
              <span style="font-size:1.35rem;color:#3B82F6;">&#10022;</span>
              <div>
                <div style="font-size:1.35rem;font-weight:700;color:#F8FAFC;line-height:1.15;">Portfolio Intelligence AI</div>
                <div style="font-size:0.85rem;color:#94A3B8;">Your personal financial research assistant — grounded in verified SEC &amp; market data</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with top_r:
        if get_ai_config()["api_key_configured"]:
            st.markdown(
                f'<div style="text-align:right;margin-top:0.35rem;"><span class="pi-badge pi-badge-pass">Connected &bull; {html.escape(st.session_state.get("selected_ai_model", DEFAULT_MODEL))}</span></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="text-align:right;margin-top:0.35rem;"><span class="pi-badge pi-badge-warn">Offline &bull; Manual Mode</span></div>',
                unsafe_allow_html=True,
            )

    # --- Compact Hero KPI Row (4 Clean Cards) ---
    render_kpi_row(
        [
            {
                "label": "Portfolio Value",
                "value": fmt_currency(analytics["total_value"], 0),
                "sub": f"{len(analytics['positions'])} holdings + {analytics['cash_weight_pct']:.1f}% cash",
                "tone": "muted",
            },
            {
                "label": "Expected Annual Return",
                "value": fmt_pct(fwd["net_expected_return_pct"]),
                "sub": f"Net after advisory & ETF fees",
                "tone": "pass",
            },
            {
                "label": "Expected Annual Gain",
                "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0),
                "sub": "Forward modeled (not guaranteed)",
                "tone": "pass",
            },
            {
                "label": "Annual Volatility",
                "value": fmt_pct(fwd["annualized_volatility_pct"]),
                "sub": f"Sharpe {fwd['forward_sharpe_ratio']:.3f} | Policy: {mandate['overall_verdict']}",
                "tone": "warn" if not mandate["mandatory_compliant"] else "info",
            },
        ]
    )

    # --- Centered Prompt Box ---
    with st.container(border=True):
        st.markdown(
            '<h2 style="text-align:center;font-size:1.3rem;font-weight:650;color:#F8FAFC;margin:0.15rem 0 0.65rem 0;">What would you like to analyze?</h2>',
            unsafe_allow_html=True,
        )
        p_col, b_col = st.columns([4.2, 0.95])
        with p_col:
            question = st.text_input(
                "Ask anything about your portfolio...",
                placeholder="Try: 'What happens if I withdraw $250,000?' or 'Sell $50,000 of Apple' or 'Rates +100 bps'",
                key="ws_question_box",
                label_visibility="collapsed",
            )
        with b_col:
            ask_clicked = st.button(
                "Ask AI ->",
                type="primary",
                key="ws_ask_btn",
                use_container_width=True,
                disabled=bool(st.session_state.get("ai_in_flight", False)),
            )
        st.caption(f"Active portfolio: {portfolio.portfolio_id} ({portfolio.name})  •  Data cutoff: {portfolio.as_of_date}")

        if ask_clicked and question.strip():
            _route_user_request(question.strip(), portfolio)

        # Quick one-click conversational prompt pills (populate only; execute on explicit Ask AI click)
        st.markdown('<div style="font-size:0.75rem;color:#94A3B8;margin-top:0.2rem;margin-bottom:0.25rem;">Try asking:</div>', unsafe_allow_html=True)
        pill_cols = st.columns(len(SAMPLE_PROMPTS))
        for pcol, (short_lbl, full_prompt) in zip(pill_cols, SAMPLE_PROMPTS):
            with pcol:
                st.button(
                    short_lbl,
                    key=f"ws_pill_{short_lbl}",
                    on_click=_apply_prompt_shortcut,
                    args=(full_prompt,),
                    use_container_width=True,
                    disabled=bool(st.session_state.get("ai_in_flight", False)),
                )

    # --- 6 Suggested Analyses Cards (2x3 Grid — populate only; execute on explicit Ask AI click) ---
    st.markdown('<div class="pi-section-label" style="margin-top:0.65rem;">Suggested analyses</div>', unsafe_allow_html=True)
    for row_start in (0, 2, 4):
        cols = st.columns(2)
        for idx in range(row_start, row_start + 2):
            card = SUGGESTED_CARDS[idx]
            with cols[idx % 2]:
                st.button(
                    f"{card['title']}\n{card['desc']}",
                    key=f"ws_card_{idx}",
                    on_click=_apply_prompt_shortcut,
                    args=(card["prompt"],),
                    use_container_width=True,
                    disabled=bool(st.session_state.get("ai_in_flight", False)),
                )

    # --- Inline Guided Workflows (Withdrawals, Contributions, Trades, Stress, Corporate+Portfolio, Exec Report) ---
    inline_wf = st.session_state.get("active_inline_workflow")
    if inline_wf:
        st.divider()
        r_name = inline_wf.get("route")
        if r_name in ("WITHDRAWAL_SIM", "CONTRIBUTION_SIM"):
            st.markdown('<div class="pi-section-label">Guided Cash-Flow & Sensitivity Simulation</div>', unsafe_allow_html=True)
            with st.container(border=True):
                render_cashflow_panel(portfolio, prefill=inline_wf.get("intent"), key_prefix="ws_cf")
        elif r_name == "TRADE_SIMULATION":
            _render_inline_trade_workflow(portfolio, analytics, inline_wf)
        elif r_name == "STRESS_SIM":
            _render_inline_stress_workflow(portfolio, inline_wf)
        elif r_name == "CORPORATE_AND_PORTFOLIO":
            _render_inline_corp_portfolio(portfolio, analytics, inline_wf)
        elif r_name == "EXECUTIVE_REPORT":
            _render_inline_exec_report(portfolio)

        if st.button("Clear Active Simulation Panel", key="ws_clear_inline_wf"):
            st.session_state["active_inline_workflow"] = None
            st.rerun()

    # --- Guided Portfolio Analysis Checklist & Structured Results ---
    bundle = st.session_state.get("guided_portfolio_bundle")
    show_checklist = st.session_state.get("guided_portfolio_active", False) or bundle is not None

    if show_checklist:
        st.divider()
        st.markdown('<div class="pi-section-label">Guided Portfolio Analysis Checklist</div>', unsafe_allow_html=True)
        cfg = render_guided_configuration_panel("portfolio_analysis", prefix="ws_gp", show_preferences=True)

        c_run, c_view, _ = st.columns([1.4, 1.0, 1.4])
        with c_run:
            btn_disabled = bool(st.session_state.get("ai_in_flight", False))
            run_clicked = st.button("Generate Analysis", type="primary", key="ws_gp_run_btn", use_container_width=True, disabled=btn_disabled)
        with c_view:
            if bundle is not None:
                if st.button("View Results ↓", key="ws_gp_jump_btn", use_container_width=True):
                    st.session_state["guided_scroll_to_results"] = True

        progress_slot = st.empty()
        if run_clicked:
            def _update_prog(steps_state):
                with progress_slot.container():
                    render_progress_status_panel(steps_state)

            with st.spinner("Running deterministic portfolio engines and validated AI briefing..."):
                try:
                    new_bundle = execute_portfolio_guided_analysis(
                        portfolio=portfolio,
                        selected_areas=cfg["selected_areas"],
                        preferences=cfg["preferences"],
                        progress_callback=_update_prog,
                    )
                    st.session_state["guided_portfolio_bundle"] = new_bundle
                    st.session_state["guided_portfolio_active"] = True
                    st.session_state["guided_scroll_to_results"] = True
                    bundle = new_bundle
                except Exception as exc:
                    st.error(f"Analysis execution encountered an error: {exc}. Click 'Generate Analysis' to retry.")
        elif bundle is not None and bundle.get("execution_steps"):
            render_progress_status_panel(bundle["execution_steps"])

        if bundle is not None:
            st.divider()
            if st.session_state.get("guided_scroll_to_results"):
                st.markdown('<div id="guided-results-anchor"></div>', unsafe_allow_html=True)
                st.session_state["guided_scroll_to_results"] = False
            render_portfolio_briefing(bundle)

    # --- Conversational Grounded Q&A History + Contextual Follow-up ---
    hist = st.session_state.get("assistant_history", [])
    if hist:
        st.divider()
        st.markdown('<div class="pi-section-label">Conversational Assistant Thread</div>', unsafe_allow_html=True)
        for idx, entry in enumerate(hist):
            st.markdown(
                f'<div class="pi-msg-user"><b>You:</b> {html.escape(str(entry["question"]))}</div>',
                unsafe_allow_html=True,
            )
            res = entry["result"]
            is_stale = res.get("portfolio_signature") != get_active_signature()
            with st.container(border=True):
                render_ai_status_header(res, is_stale=is_stale)
                audit = res.get("corrective_audit") or {}
                if audit.get("attempted"):
                    st.caption(
                        f"Bounded corrective validation retry (1/1): initial={audit.get('initial_errors')} -> final={audit.get('final_status')}."
                    )
                parsed = res["envelope"].parsed_json if res.get("envelope") else None
                if parsed:
                    render_safe_md(f"**Direct Answer:** {parsed.get('direct_answer', '')}")
                    render_safe_md(f"**Plain-English Explanation:** {parsed.get('beginner_explanation', '')}")
                    cited = parsed.get("cited_tickers", [])
                    if cited:
                        st.caption("Referenced Securities: " + ", ".join(str(x) for x in cited))
                    if parsed.get("missing_calculations_or_inputs"):
                        st.caption(f"Missing Inputs / Scope: {parsed['missing_calculations_or_inputs']}")
                else:
                    render_manual_protocol_fallback(res, f"ws_ask_{idx}")

    # --- Alerts + Expandable Portfolio Details (when not inside full guided briefing) ---
    if not bundle:
        _render_portfolio_intelligence_alerts(analytics, mandate)
        with st.expander("Portfolio Charts & Detailed Holdings", expanded=False):
            c1, c2 = st.columns(2)
            with c1:
                st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
            with c2:
                st.plotly_chart(chart_asset_class_allocation(analytics), use_container_width=True)

            series = compute_portfolio_historical_series(portfolio)
            st.plotly_chart(chart_historical_performance(series), use_container_width=True)

            rows = [
                {
                    "Ticker": pos["ticker"],
                    "Name": UNIVERSE[pos["ticker"]].name,
                    "Asset Class": pos["asset_class"],
                    "Shares": fmt_shares(pos["quantity"], 2),
                    "Price": fmt_currency(pos["unadj_price"], 2),
                    "Market Value": fmt_currency(pos["market_value"], 0),
                    "Weight": fmt_pct(pos["weight_pct"]),
                    "Risk Contrib": fmt_pct(analytics["risk_contributions_pct"].get(pos["ticker"], 0.0)),
                }
                for pos in analytics["positions"]
            ]
            rows.append(
                {
                    "Ticker": "CASH",
                    "Name": "Cash & Equivalents",
                    "Asset Class": "cash",
                    "Shares": "—",
                    "Price": "$1.00",
                    "Market Value": fmt_currency(analytics["cash_balance"], 0),
                    "Weight": fmt_pct(analytics["cash_weight_pct"]),
                    "Risk Contrib": "0.00%",
                }
            )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.caption(f"Financial data cutoff: {portfolio.as_of_date} • FIN 439 Educational & Decision-Support Platform")
