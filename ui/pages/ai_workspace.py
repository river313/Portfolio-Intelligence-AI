"""
ui/pages/ai_workspace.py — AI-First Investment Workspace (Primary Landing Page)

Combines compact portfolio KPI cards, conversational AI Q&A, bounded NL-to-Trade
confirmation routing, Portfolio Analyst synthesis, real quick actions, automatic
risk/mandate intelligence alerts, and collapsible detailed charts & holdings.
"""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from ai.portfolio_analyst import answer_portfolio_question, generate_portfolio_analysis
from ai.trade_analyst import generate_trade_analysis
from ai.workflow_router import parse_trade_workflow_intent
from core.mandate_engine import evaluate_mandate
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.trade_simulator import simulate_trade
from core.universe import ALL_MARKET_TICKERS, UNIVERSE
from ui.charts import (
    chart_asset_class_allocation,
    chart_before_after_weights,
    chart_historical_performance,
    chart_portfolio_allocation,
)
from ui.components import (
    render_ai_status_header,
    render_before_after_comparison,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_safe_md,
)
from ui.formatting import (
    fmt_bps,
    fmt_currency,
    fmt_pct,
    fmt_pp,
    fmt_ratio,
    fmt_shares,
)
from ui.state import get_active_signature, get_slot_staleness, set_active_portfolio
from ui.theme import COLORS

QUICK_PROMPTS = [
    "Why is my portfolio failing or passing its mandate limits right now?",
    "Which holdings drive most of my portfolio risk vs. capital weight?",
    "What happens if I buy $50,000 more of IREN?",
    "How do ETF look-through limitations affect my risk reading?",
]


def _render_portfolio_intelligence_alerts(analytics: dict, mandate: dict) -> None:
    """Render live deterministic risk & restriction callouts derived purely from engine outputs."""
    st.markdown('<div class="pi-section-label">Portfolio Intelligence Alerts</div>', unsafe_allow_html=True)
    alerts_rendered = 0

    # 1. Highlight disproportionate risk contributors (>2x weight share & >= 10% variance)
    rc = analytics.get("risk_contributions_pct", {})
    weights = analytics.get("weights", {})
    for tkr, risk_pct in sorted(rc.items(), key=lambda x: x[1], reverse=True):
        w_pct = weights.get(tkr, 0.0) * 100.0
        if risk_pct >= 15.0 and w_pct > 0 and (risk_pct / w_pct) >= 2.0:
            alerts_rendered += 1
            st.markdown(
                f"""
                <div class="pi-alert-row">
                  <div style="font-weight:600;color:{COLORS['warning']};font-size:0.9rem;">Concentration Risk — {html.escape(tkr)}</div>
                  <div style="color:{COLORS['text_primary']};font-size:0.86rem;margin-top:0.18rem;">
                    {html.escape(tkr)} represents {w_pct:.2f}% of your capital but accounts for {risk_pct:.2f}% of modeled portfolio risk.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # 2. Surface mandatory / objective mandate failures directly
    for r in mandate.get("rules", []):
        if r.get("status") == "FAIL":
            alerts_rendered += 1
            is_mand = r.get("category") == "MANDATORY"
            cls = "pi-alert-row pi-alert-row-fail" if is_mand else "pi-alert-row"
            clr = COLORS["negative"] if is_mand else COLORS["warning"]
            title_lbl = "Investment Restriction Breach" if is_mand else "Objective Alert"
            st.markdown(
                f"""
                <div class="{cls}">
                  <div style="font-weight:600;color:{clr};font-size:0.9rem;">{html.escape(title_lbl)} — {html.escape(str(r.get('name', '')))}</div>
                  <div style="color:{COLORS['text_primary']};font-size:0.86rem;margin-top:0.18rem;">
                    Observed: {html.escape(str(r.get('observed', '')))} (Limit: {html.escape(str(r.get('threshold', '')))}). {html.escape(str(r.get('detail', '')))}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if alerts_rendered == 0:
        st.success("No active concentration distortions or policy breaches detected on direct holdings.")


def _render_routed_trade_panel(portfolio, analytics) -> None:
    """Render bounded step-by-step confirmation and simulation execution for NL trade requests."""
    intent = st.session_state.get("pending_workflow_intent")
    routed_imp = st.session_state.get("routed_trade_simulation")
    if not intent and not routed_imp:
        return

    with st.container(border=True):
        st.markdown("#### Guided Trade Simulation Workflow")
        if intent:
            st.caption(f"Parsed from request: \"{intent['original_query']}\" — Explicit human confirmation required before running simulation.")
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                act = st.selectbox(
                    "Action",
                    ["BUY", "INCREASE", "SELL", "REDUCE"],
                    index=["BUY", "INCREASE", "SELL", "REDUCE"].index(intent["action"]) if intent.get("action") in {"BUY", "INCREASE", "SELL", "REDUCE"} else 0,
                    key="rt_action",
                )
            with c2:
                held = [h.ticker for h in portfolio.holdings if h.quantity > 0]
                t_opts = held if act in {"SELL", "REDUCE"} and held else ALL_MARKET_TICKERS
                default_t = intent.get("ticker") if intent.get("ticker") in t_opts else t_opts[0]
                tkr = st.selectbox("Security", t_opts, index=t_opts.index(default_t), key="rt_ticker")
            with c3:
                mode = st.selectbox("Unit", ["dollars", "shares"], index=0 if intent.get("amount_mode", "dollars") == "dollars" else 1, key="rt_mode")
            with c4:
                raw_amt = float(intent.get("amount") or (50_000.0 if mode == "dollars" else 100.0))
                safe_amt = max(1.0, min(500_000_000.0, raw_amt))
                amt = st.number_input(
                    "Amount",
                    min_value=1.0,
                    max_value=500_000_000.0,
                    value=safe_amt,
                    step=1000.0 if mode == "dollars" else 10.0,
                    key="rt_amount",
                )

            fund_src = intent.get("funding_source") or "CASH"
            fund_tkr = intent.get("funding_ticker")
            if act in ("BUY", "INCREASE"):
                f1, f2 = st.columns(2)
                with f1:
                    if "funding_source" in (intent.get("missing_fields") or []):
                        st.info("Step 3: Choose a funding source below before confirming.")
                    fund_src = st.selectbox(
                        "Funding Source",
                        ["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"],
                        index=["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"].index(fund_src) if fund_src in {"CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"} else 0,
                        key="rt_fund_src",
                    )
                with f2:
                    if fund_src == "SELL_HOLDING":
                        sell_opts = [t for t in held if t != tkr]
                        fund_tkr = st.selectbox(
                            "Sell Holding to Fund",
                            sell_opts or ["None"],
                            index=sell_opts.index(fund_tkr) if fund_tkr in sell_opts else 0,
                            key="rt_fund_tkr",
                        )

            b1, b2 = st.columns([1.2, 1.0])
            with b1:
                if st.button("Confirm & Run Simulation", type="primary", key="rt_exec_btn"):
                    try:
                        imp = simulate_trade(
                            portfolio=portfolio,
                            action=act,
                            ticker=tkr,
                            amount=float(amt),
                            amount_mode=mode,
                            funding_source=fund_src,
                            funding_ticker=fund_tkr if fund_src == "SELL_HOLDING" else None,
                        )
                        st.session_state["routed_trade_simulation"] = imp
                        st.session_state["last_trade_impact"] = imp
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Simulation rejected by deterministic engine: {exc}")
            with b2:
                if st.button("Dismiss Proposal", key="rt_dismiss_btn"):
                    st.session_state["pending_workflow_intent"] = None
                    st.session_state["routed_trade_simulation"] = None
                    st.rerun()

        if routed_imp:
            deltas = routed_imp.deltas
            render_kpi_row(
                [
                    {"label": "Executed Size (Hypothetical)", "value": fmt_currency(routed_imp.executed_dollars, 0), "sub": f"{fmt_shares(routed_imp.executed_shares, 2)} shares | Tx Cost {fmt_currency(routed_imp.transaction_cost_usd, 2)}", "tone": "info"},
                    {"label": "Net Return Shift", "value": fmt_pp(deltas["net_expected_return_pp"]), "sub": f"Post: {fmt_pct(routed_imp.post_analytics['modeled_forward']['net_expected_return_pct'])}", "tone": "pass" if deltas["net_expected_return_pp"] >= 0 else "warn"},
                    {"label": "Volatility Shift", "value": fmt_pp(deltas["volatility_pp"]), "sub": f"Post Vol: {fmt_pct(routed_imp.post_analytics['modeled_forward']['annualized_volatility_pct'])}", "tone": "pass" if deltas["volatility_pp"] <= 0 else "warn"},
                    {"label": "Post Mandate Status", "value": "COMPLIANT" if routed_imp.post_mandate["mandatory_compliant"] else "BREACH", "sub": f"Failures: {len(routed_imp.post_mandate['mandatory_failures'])}", "tone": "pass" if routed_imp.post_mandate["mandatory_compliant"] else "fail"},
                ]
            )
            c_ch, c_tb = st.columns([1.0, 1.1])
            with c_ch:
                st.plotly_chart(chart_before_after_weights(routed_imp.pre_analytics, routed_imp.post_analytics), use_container_width=True)
            with c_tb:
                pre_f = routed_imp.pre_analytics["modeled_forward"]
                post_f = routed_imp.post_analytics["modeled_forward"]
                render_before_after_comparison(
                    [
                        {"Metric": "Cash Weight", "Before": fmt_pct(routed_imp.pre_analytics["cash_weight_pct"]), "After": fmt_pct(routed_imp.post_analytics["cash_weight_pct"]), "Delta": fmt_pp(routed_imp.post_analytics["cash_weight_pct"] - routed_imp.pre_analytics["cash_weight_pct"])},
                        {"Metric": "Net Expected Return", "Before": fmt_pct(pre_f["net_expected_return_pct"]), "After": fmt_pct(post_f["net_expected_return_pct"]), "Delta": fmt_pp(deltas["net_expected_return_pp"])},
                        {"Metric": "Annual Volatility", "Before": fmt_pct(pre_f["annualized_volatility_pct"]), "After": fmt_pct(post_f["annualized_volatility_pct"]), "Delta": fmt_pp(deltas["volatility_pp"])},
                        {"Metric": "Forward Sharpe", "Before": fmt_ratio(pre_f["forward_sharpe_ratio"]), "After": fmt_ratio(post_f["forward_sharpe_ratio"]), "Delta": f"{deltas['forward_sharpe_delta']:+.3f}"},
                        {"Metric": "Max Direct Issuer", "Before": fmt_pct(routed_imp.pre_analytics["max_direct_issuer_pct"]), "After": fmt_pct(routed_imp.post_analytics["max_direct_issuer_pct"]), "Delta": fmt_pp(deltas["max_direct_issuer_pp"])},
                    ],
                    title="Hypothetical Pre-Trade vs. Post-Trade Metrics",
                )

            act_c1, act_c2 = st.columns(2)
            btn_disabled = bool(st.session_state.get("ai_in_flight", False))
            with act_c1:
                if st.button("Explain Trade Impact with AI Analyst", type="primary", key="rt_ai_explain_btn", disabled=btn_disabled):
                    st.session_state["ai_in_flight"] = True
                    try:
                        with st.spinner("Generating grounded Trade Analyst review..."):
                            ta_res = generate_trade_analysis(routed_imp, active_portfolio=portfolio)
                            st.session_state["ai_results"]["trade_analysis"] = ta_res
                    finally:
                        st.session_state["ai_in_flight"] = False
            with act_c2:
                if st.button("Apply Hypothetical Trade to Active Portfolio", key="rt_commit_btn"):
                    set_active_portfolio(routed_imp.post_portfolio)
                    st.success("Applied simulated trade to active portfolio.")
                    st.rerun()

            ta = st.session_state["ai_results"].get("trade_analysis")
            if ta:
                render_ai_status_header(ta, is_stale=get_slot_staleness("trade_analysis"))
                parsed_ta = ta["envelope"].parsed_json if ta.get("envelope") else None
                if parsed_ta:
                    render_safe_md(f"**Plain-English Trade Summary:** {parsed_ta.get('beginner_summary', '')}")
                    render_safe_md(f"**Institutional Assessment:** {parsed_ta.get('professional_analysis', '')}")
                    render_safe_md(f"**Mandate & Risk Tradeoff:** {parsed_ta.get('mandate_and_risk_tradeoff', '')}")
                else:
                    render_manual_protocol_fallback(ta, "rt_trade_analysis")


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    stress_res = st.session_state.get("last_stress_result")
    scen_loss = (
        stress_res.get("portfolio_pct_impact")
        if stress_res and stress_res.get("corporate_validation_passed") and stress_res.get("portfolio_scenario_status") == "COMPUTED"
        else None
    )
    mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=scen_loss)

    verdict = mandate["overall_verdict"]
    verdict_tone = "pass" if verdict == "COMPLIANT" else ("fail" if "NON-COMPLIANT" in verdict else "warn")

    render_eyebrow_header(
        "Portfolio Intelligence AI",
        "Your investment workspace",
        f"{portfolio.name} — Understand your portfolio, test decisions, and review grounded analysis as of {portfolio.as_of_date}.",
        badges=[
            (portfolio.constraints.preset_name, "info"),
            (verdict, verdict_tone),
        ],
    )

    fwd = analytics["modeled_forward"]
    pdr = analytics["parametric_downside_risk"]
    tgt_ret = portfolio.constraints.target_net_return_pct or 0.0

    # Compact 4-card KPI overview
    render_kpi_row(
        [
            {
                "label": "Portfolio Value",
                "value": fmt_currency(analytics["total_value"], 0),
                "sub": f"Cash Cushion: {fmt_pct(analytics['cash_weight_pct'])}",
                "tone": "muted",
            },
            {
                "label": "Expected Annual Return",
                "value": fmt_pct(fwd["net_expected_return_pct"]),
                "sub": f"Net after {fmt_bps(fwd['total_fee_drag_bps'])} fee drag",
                "tone": "pass" if fwd["net_expected_return_pct"] >= tgt_ret else "warn",
            },
            {
                "label": "Expected Annual Gain",
                "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0),
                "sub": "CAPM modeled forward estimate",
                "tone": "pass" if fwd["expected_annual_dollar_gain"] >= 0 else "fail",
            },
            {
                "label": "Annual Volatility",
                "value": fmt_pct(fwd["annualized_volatility_pct"]),
                "sub": f"Sharpe {fmt_ratio(fwd['forward_sharpe_ratio'])} | 95% VaR {fmt_pct(pdr['one_year_95_var_pct'])}",
                "tone": "muted",
            },
        ]
    )

    # --- Centerpiece: Conversational AI Analyst ---
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    with st.container(border=True):
        top_l, top_r = st.columns([2.0, 1.1])
        with top_l:
            st.markdown("#### Your AI investment analyst")
            st.caption("Ask any portfolio question or request a trade simulation (session-scoped memory, zero fabricated math).")
        with top_r:
            exp_mode = st.selectbox(
                "Explanation Framing",
                ["Both (Plain-English & Institutional)", "Beginner Plain-English", "Institutional Professional"],
                index=["Both (Plain-English & Institutional)", "Beginner Plain-English", "Institutional Professional"].index(
                    st.session_state.get("ai_explanation_mode", "Both (Plain-English & Institutional)")
                ),
                key="ws_exp_mode_sel",
            )
            st.session_state["ai_explanation_mode"] = exp_mode

        with st.form("ws_ai_chat_form", clear_on_submit=False):
            prompt_val = st.text_area(
                "Question or Action Request",
                value=st.session_state.get("ws_question_input", ""),
                placeholder="Ask anything about your portfolio or try: 'What happens if I buy $50,000 more of IREN?'",
                height=84,
                label_visibility="collapsed",
                key="ws_question_box",
            )
            f_left, f_right = st.columns([2.8, 0.9])
            with f_left:
                st.caption(f"Grounded in deterministic engine state as of {portfolio.as_of_date}")
            with f_right:
                ask_submitted = st.form_submit_button("Ask AI", type="primary", use_container_width=True, disabled=btn_disabled)

        st.caption("Try a suggested prompt:")
        sq_cols = st.columns(2)
        for idx, q_txt in enumerate(QUICK_PROMPTS):
            with sq_cols[idx % 2]:
                if st.button(q_txt, key=f"ws_sq_{idx}", use_container_width=True, disabled=btn_disabled):
                    st.session_state["ws_question_input"] = q_txt
                    st.rerun()

    if ask_submitted and prompt_val.strip():
        clean_q = prompt_val.strip()
        st.session_state["ws_question_input"] = clean_q
        routed = parse_trade_workflow_intent(clean_q, portfolio)
        if routed is not None:
            st.session_state["pending_workflow_intent"] = routed
            st.session_state["routed_trade_simulation"] = None
            st.rerun()
        else:
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Analyzing active holdings, return drivers, and mandate rules..."):
                    qa_res = answer_portfolio_question(portfolio, clean_q)
                    st.session_state["ai_results"]["ask_portfolio"] = qa_res
                    st.session_state["assistant_history"].insert(0, {"question": clean_q, "result": qa_res})
                    st.session_state["assistant_history"] = st.session_state["assistant_history"][:6]
            finally:
                st.session_state["ai_in_flight"] = False

    # Bounded NL-to-Trade Simulation Workflow Panel (if triggered)
    _render_routed_trade_panel(portfolio, analytics)

    # Conversation History (if any Q&A exists)
    hist = st.session_state.get("assistant_history", [])
    if hist:
        st.markdown('<div class="pi-section-label">Session Conversation History</div>', unsafe_allow_html=True)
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
                        f"Bounded corrective validation retry ran (1/1): initial rejection={audit.get('initial_errors')} -> final={audit.get('final_status')}."
                    )
                parsed = res["envelope"].parsed_json if res.get("envelope") else None
                if parsed:
                    mode_sel = st.session_state.get("ai_explanation_mode", "Both (Plain-English & Institutional)")
                    if mode_sel in ("Both (Plain-English & Institutional)", "Institutional Professional"):
                        st.markdown("**Direct Answer**")
                        render_safe_md(parsed.get("direct_answer", ""))
                    if mode_sel in ("Both (Plain-English & Institutional)", "Beginner Plain-English"):
                        st.markdown("**Plain-English Explanation**")
                        render_safe_md(parsed.get("beginner_explanation", ""))
                    cited = parsed.get("cited_tickers", [])
                    if cited:
                        st.caption("Referenced Securities: " + ", ".join(str(x) for x in cited))
                    missing = parsed.get("missing_calculations_or_inputs")
                    if missing:
                        st.caption(f"Scope / Missing Inputs: {missing}")
                else:
                    render_manual_protocol_fallback(res, f"ws_ask_{idx}")

    # --- Quick Explore Actions (every control navigates or executes real workflow) ---
    st.markdown('<div class="pi-section-label">Explore Your Portfolio</div>', unsafe_allow_html=True)
    e1, e2 = st.columns(2)
    with e1:
        with st.container(border=True):
            st.markdown("**Analyze my portfolio**")
            st.caption("Strengths, return attribution, fees, and policy breaches.")
            if st.button("Run / View Portfolio Analysis", key="ws_act_analyze", type="primary", use_container_width=True, disabled=btn_disabled):
                cached_pa = st.session_state["ai_results"].get("portfolio_analysis")
                if cached_pa and cached_pa.get("portfolio_signature") == get_active_signature() and cached_pa["validation"].is_valid:
                    st.session_state["ws_show_pa"] = True
                else:
                    st.session_state["ai_in_flight"] = True
                    try:
                        with st.spinner("Generating Portfolio Analyst briefing..."):
                            res_pa = generate_portfolio_analysis(portfolio)
                            st.session_state["ai_results"]["portfolio_analysis"] = res_pa
                            st.session_state["ws_show_pa"] = True
                    finally:
                        st.session_state["ai_in_flight"] = False

        with st.container(border=True):
            st.markdown("**Understand my risk**")
            st.caption("Variance decomposition, correlations, and stress impact.")
            if st.button("Open Stress & Risk Lab", key="ws_act_risk", use_container_width=True):
                st.session_state["nav_section"] = "Decision Lab"
                st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
                st.rerun()

    with e2:
        with st.container(border=True):
            st.markdown("**Simulate a trade**")
            st.caption("Test buys, sells, funding sources, and rebalances.")
            if st.button("Open Trade Simulator", key="ws_act_trade", use_container_width=True):
                st.session_state["nav_section"] = "Decision Lab"
                st.session_state["decision_lab_workflow"] = "Simulate a trade"
                st.rerun()

        with st.container(border=True):
            st.markdown("**Research an investment**")
            st.caption("SEC 10-K filings, DCF intrinsic value, and scenario bridge.")
            if st.button("Open Investment Research", key="ws_act_research", use_container_width=True):
                st.session_state["nav_section"] = "Investment Research"
                st.rerun()

    if st.button("Generate an executive report", key="ws_act_report", use_container_width=True):
        st.session_state["nav_section"] = "Reports"
        st.rerun()

    # Portfolio Analyst Output Panel (shown cleanly full-width when generated or requested, never squeezing tables!)
    pa = st.session_state["ai_results"].get("portfolio_analysis")
    if pa:
        with st.container(border=True):
            pa_top1, pa_top2 = st.columns([3.0, 1.0])
            with pa_top1:
                st.markdown("#### AI Portfolio Analyst Synthesis")
            with pa_top2:
                if st.button("Refresh Analysis", key="ws_refresh_pa_btn", use_container_width=True, disabled=btn_disabled):
                    st.session_state["ai_in_flight"] = True
                    try:
                        with st.spinner("Regenerating Portfolio Analyst brief..."):
                            st.session_state["ai_results"]["portfolio_analysis"] = generate_portfolio_analysis(portfolio)
                    finally:
                        st.session_state["ai_in_flight"] = False
                    st.rerun()

            render_ai_status_header(pa, is_stale=get_slot_staleness("portfolio_analysis"))
            parsed_pa = pa["envelope"].parsed_json if pa.get("envelope") else None
            if parsed_pa:
                mode_sel = st.session_state.get("ai_explanation_mode", "Both (Plain-English & Institutional)")
                if mode_sel in ("Both (Plain-English & Institutional)", "Beginner Plain-English"):
                    st.markdown("**Plain-English Overview**")
                    render_safe_md(parsed_pa.get("beginner_summary", ""))
                if mode_sel in ("Both (Plain-English & Institutional)", "Institutional Professional"):
                    st.markdown("**Institutional Analysis**")
                    render_safe_md(parsed_pa.get("professional_analysis", ""))
                st.markdown("**Mandate Assessment**")
                render_safe_md(parsed_pa.get("mandate_assessment", ""))
                drivers = parsed_pa.get("concentration_and_risk_drivers", [])
                if drivers:
                    st.markdown("**Concentration & Risk Drivers**")
                    for item in drivers:
                        render_safe_md(f"- {item}")
            else:
                render_manual_protocol_fallback(pa, "ws_pa")

    # Automatic Risk & Policy Intelligence Alerts
    _render_portfolio_intelligence_alerts(analytics, mandate)

    # Collapsible Financial Charts & Detailed Holdings Table
    with st.expander("Portfolio Charts & Detailed Holdings", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
        with c2:
            st.plotly_chart(chart_asset_class_allocation(analytics), use_container_width=True)

        series = compute_portfolio_historical_series(portfolio)
        st.plotly_chart(chart_historical_performance(series), use_container_width=True)
        if series.get("available"):
            hist_data = analytics["historical_trailing"]
            st.caption(
                f"Trailing 60M Historical ({hist_data['benchmark_ticker']} benchmark): CAGR {fmt_pct(hist_data['historical_cagr_pct'])}, "
                f"Max Drawdown {fmt_pct(hist_data['historical_max_drawdown_pct'])}, Beta {fmt_ratio(hist_data['portfolio_beta_vs_benchmark'])}. "
                "Constant-weight back-test; NOT realized user returns or forward guarantee."
            )

        rows = []
        for pos in analytics["positions"]:
            rows.append(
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
            )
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
