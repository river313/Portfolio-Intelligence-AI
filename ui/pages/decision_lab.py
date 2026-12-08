"""
ui/pages/decision_lab.py — Unified Decision Lab (Trade Simulation, Stress Testing & Critical Review)
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.risk_analyst import generate_critical_review, generate_stress_analysis
from ai.trade_analyst import generate_trade_analysis
from core.corporate_dcf import COMPANY_PROFILES
from core.models import ScenarioDefinition
from core.portfolio_engine import analyze_portfolio
from core.scenario_bridge import (
    compare_pre_post_trade_stress,
    run_corporate_to_portfolio_stress,
)
from core.trade_simulator import simulate_trade
from core.universe import ALL_MARKET_TICKERS, UNIVERSE
from ui.charts import (
    chart_before_after_weights,
    chart_correlation_heatmap,
    chart_stress_impacts,
    chart_weight_vs_risk_contribution,
)
from ui.components import (
    render_ai_status_header,
    render_before_after_comparison,
    render_empty_state,
    render_eyebrow_header,
    render_kpi_row,
    render_mandate_table,
    render_manual_protocol_fallback,
    render_refusal_panel,
    render_safe_md,
)
from ui.formatting import fmt_currency, fmt_pct, fmt_pp, fmt_ratio, fmt_shares
from ui.state import get_slot_staleness, set_active_portfolio

WORKFLOWS = [
    "Simulate a trade",
    "Stress-test my portfolio",
    "Review investment risks and contradictions",
]


def _render_trade_workflow(portfolio, analytics) -> None:
    held_tickers = [h.ticker for h in portfolio.holdings if h.quantity > 0]
    st.caption(
        f"Hypothetical transaction simulator with strict cash conservation and {portfolio.constraints.transaction_cost_bps:.1f} bps friction."
    )

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.0, 1.0, 1.0, 1.2])
        with c1:
            action = st.selectbox("Action", ["BUY", "SELL", "INCREASE", "REDUCE", "REBALANCE"], key="dl_ts_action")
        with c2:
            ticker_options = held_tickers if action in {"SELL", "REDUCE"} and held_tickers else ALL_MARKET_TICKERS
            ticker = st.selectbox("Security", ticker_options, key="dl_ts_ticker", disabled=(action == "REBALANCE"))
        with c3:
            amt_mode = st.selectbox("Unit", ["dollars", "shares"], key="dl_ts_mode", disabled=(action == "REBALANCE"))
        with c4:
            amt_val = st.number_input(
                "Dollars ($)" if amt_mode == "dollars" else "Shares",
                min_value=1.0,
                max_value=500_000_000.0,
                value=50_000.0 if amt_mode == "dollars" else 100.0,
                step=1000.0 if amt_mode == "dollars" else 10.0,
                key="dl_ts_amount",
                disabled=(action == "REBALANCE"),
            )

        funding_source = "CASH"
        funding_ticker = None
        rebalance_weights = None

        if action in {"BUY", "INCREASE"}:
            f1, f2 = st.columns(2)
            with f1:
                funding_source = st.selectbox("Funding Source", ["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"], key="dl_ts_fund_src")
            with f2:
                sell_choices = [t for t in held_tickers if t != ticker]
                if funding_source == "SELL_HOLDING":
                    funding_ticker = st.selectbox("Sell Which Holding?", sell_choices or ["No other holding"], key="dl_ts_fund_tkr")
        elif action == "REBALANCE":
            st.caption("Target Rebalance Weights (%) across universe and CASH:")
            rebalance_weights = {}
            r_cols = st.columns(4)
            cur_w = analytics["weights"]
            for idx, t in enumerate(ALL_MARKET_TICKERS + ["CASH"]):
                with r_cols[idx % 4]:
                    w_val = st.number_input(
                        f"{t} (%)",
                        min_value=0.0,
                        max_value=100.0,
                        value=float(round(cur_w.get(t, 0.0) * 100.0, 2)),
                        step=1.0,
                        key=f"dl_ts_reb_{t}",
                    )
                    rebalance_weights[t] = w_val / 100.0

        if st.button("Simulate Trade Impact", type="primary", key="dl_ts_run_btn"):
            try:
                if action in {"BUY", "INCREASE"} and funding_source == "SELL_HOLDING" and (not held_tickers or funding_ticker == "No other holding"):
                    st.error("No distinct existing holding available to sell as a funding source.")
                else:
                    clean_reb = None
                    if action == "REBALANCE" and rebalance_weights:
                        tot_w = sum(rebalance_weights.values())
                        if tot_w <= 0:
                            raise ValueError("Rebalance weights must sum to a positive total.")
                        clean_reb = {k: v / tot_w for k, v in rebalance_weights.items() if v > 0}
                    impact = simulate_trade(
                        portfolio=portfolio,
                        action=action,
                        ticker=ticker,
                        amount=float(amt_val),
                        amount_mode=amt_mode,
                        funding_source=funding_source,
                        funding_ticker=funding_ticker,
                        target_weights=clean_reb,
                    )
                    st.session_state["last_trade_impact"] = impact
                    st.success("Hypothetical trade simulated and cash-reconciled.")
            except Exception as exc:
                st.error(f"Simulation rejected: {exc}")

    impact = st.session_state.get("last_trade_impact")
    if not impact:
        render_empty_state("No Trade Simulated Yet", "Configure an action above to inspect before-and-after metrics and AI trade guidance.")
        return

    deltas = impact.deltas
    cash_w_delta = impact.post_analytics["cash_weight_pct"] - impact.pre_analytics["cash_weight_pct"]
    eq_w_delta = impact.post_analytics["equity_weight_pct"] - impact.pre_analytics["equity_weight_pct"]
    render_kpi_row(
        [
            {"label": "Hypothetical Trade Size", "value": fmt_currency(impact.executed_dollars, 0), "sub": f"{fmt_shares(impact.executed_shares, 2)} shares @ {fmt_currency(impact.execution_unadjusted_price, 2)}", "tone": "info"},
            {"label": "Expected Return Shift", "value": fmt_pp(deltas["net_expected_return_pp"]), "sub": f"Post: {fmt_pct(impact.post_analytics['modeled_forward']['net_expected_return_pct'])}", "tone": "pass" if deltas["net_expected_return_pp"] >= 0 else "warn"},
            {"label": "Volatility Shift", "value": fmt_pp(deltas["volatility_pp"]), "sub": f"Post Vol: {fmt_pct(impact.post_analytics['modeled_forward']['annualized_volatility_pct'])}", "tone": "pass" if deltas["volatility_pp"] <= 0 else "warn"},
            {"label": "Turnover & Cash Check", "value": fmt_pct(impact.turnover_pct), "sub": f"Tx Cost: {fmt_currency(impact.transaction_cost_usd, 2)} | Recon: {'OK' if impact.reconciliation_ok else 'ERR'}", "tone": "pass" if impact.reconciliation_ok else "fail"},
        ]
    )

    c_ch, c_tb = st.columns([1.05, 1.0])
    with c_ch:
        st.plotly_chart(chart_before_after_weights(impact.pre_analytics, impact.post_analytics), use_container_width=True)
    with c_tb:
        pre_f = impact.pre_analytics["modeled_forward"]
        post_f = impact.post_analytics["modeled_forward"]
        render_before_after_comparison(
            [
                {"Metric": "Total Portfolio Value", "Before": fmt_currency(impact.pre_analytics["total_value"], 0), "After": fmt_currency(impact.post_analytics["total_value"], 0), "Change": fmt_currency(deltas["total_value_usd"], 0, signed=True)},
                {"Metric": "Cash Weight", "Before": fmt_pct(impact.pre_analytics["cash_weight_pct"]), "After": fmt_pct(impact.post_analytics["cash_weight_pct"]), "Change": fmt_pp(cash_w_delta)},
                {"Metric": "Equity Weight", "Before": fmt_pct(impact.pre_analytics["equity_weight_pct"]), "After": fmt_pct(impact.post_analytics["equity_weight_pct"]), "Change": fmt_pp(eq_w_delta)},
                {"Metric": "Net Expected Return", "Before": fmt_pct(pre_f["net_expected_return_pct"]), "After": fmt_pct(post_f["net_expected_return_pct"]), "Change": fmt_pp(deltas["net_expected_return_pp"])},
                {"Metric": "Annualized Volatility", "Before": fmt_pct(pre_f["annualized_volatility_pct"]), "After": fmt_pct(post_f["annualized_volatility_pct"]), "Change": fmt_pp(deltas["volatility_pp"])},
                {"Metric": "Forward Sharpe", "Before": fmt_ratio(pre_f["forward_sharpe_ratio"]), "After": fmt_ratio(post_f["forward_sharpe_ratio"]), "Change": f"{deltas['forward_sharpe_delta']:+.3f}"},
                {"Metric": "Max Direct Issuer", "Before": fmt_pct(impact.pre_analytics["max_direct_issuer_pct"]), "After": fmt_pct(impact.post_analytics["max_direct_issuer_pct"]), "Change": fmt_pp(deltas["max_direct_issuer_pp"])},
            ]
        )

    if st.button("Apply Hypothetical Trade to Active Portfolio", key="dl_ts_commit_btn"):
        set_active_portfolio(impact.post_portfolio)
        st.success("Committed simulated trade to active portfolio.")
        st.rerun()

    with st.expander("Post-Trade Mandate Impact Breakdown", expanded=False):
        render_mandate_table(impact.post_mandate)

    st.divider()
    st.subheader("AI Trade Decision Evaluation")
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Explain Trade Impact with AI", type="primary", key="dl_ts_ai_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Evaluating trade risk-return tradeoff and policy compliance..."):
                st.session_state["ai_results"]["trade_analysis"] = generate_trade_analysis(impact, active_portfolio=portfolio)
        finally:
            st.session_state["ai_in_flight"] = False

    ta = st.session_state["ai_results"].get("trade_analysis")
    if ta:
        render_ai_status_header(ta, is_stale=get_slot_staleness("trade_analysis"))
        parsed = ta["envelope"].parsed_json if ta.get("envelope") else None
        if parsed:
            a1, a2 = st.columns(2)
            with a1:
                st.markdown("**Plain-English Trade Summary**")
                render_safe_md(parsed.get("beginner_summary", ""))
                st.markdown("**Corporate Valuation Considerations**")
                render_safe_md(parsed.get("corporate_valuation_considerations", ""))
            with a2:
                st.markdown("**Institutional Trade Analysis**")
                render_safe_md(parsed.get("professional_analysis", ""))
                st.markdown("**Mandate & Risk Tradeoff**")
                render_safe_md(parsed.get("mandate_and_risk_tradeoff", ""))
            render_safe_md(f"**Unconditional Improvement?** `{parsed.get('is_unconditional_improvement', False)}` — {parsed.get('metric_changes_explained', '')}")
        else:
            render_manual_protocol_fallback(ta, "dl_trade_analysis")


def _render_stress_workflow(portfolio, analytics) -> None:
    pdr = analytics["parametric_downside_risk"]
    hist = analytics["historical_trailing"]
    render_kpi_row(
        [
            {"label": "Annualized Volatility", "value": fmt_pct(analytics["modeled_forward"]["annualized_volatility_pct"]), "sub": "Covariance-modeled", "tone": "info"},
            {"label": "1-Year 95% Parametric VaR", "value": fmt_pct(pdr["one_year_95_var_pct"]), "sub": f"5th Pct Return: {fmt_pct(pdr['fifth_percentile_net_return_pct'])}", "tone": "warn"},
            {"label": "Prob(Loss > Threshold)", "value": fmt_pct(pdr["prob_loss_exceeding_threshold_pct"]), "sub": f"Alert > {portfolio.constraints.downside_alert_pct:.1f}%", "tone": "muted"},
            {"label": "60M Historical Max Drawdown", "value": fmt_pct(hist["historical_max_drawdown_pct"]), "sub": f"Beta: {fmt_ratio(hist['portfolio_beta_vs_benchmark'])}", "tone": "muted"},
        ]
    )

    with st.expander("Portfolio Risk Attribution & Correlation Charts", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(chart_weight_vs_risk_contribution(analytics), use_container_width=True)
        with c2:
            st.plotly_chart(chart_correlation_heatmap(analytics), use_container_width=True)

    st.subheader("Corporate-to-Portfolio Stress Test")
    with st.container(border=True):
        equity_choices = [t for t in ALL_MARKET_TICKERS if UNIVERSE[t].asset_class == "equity"]
        s1, s2, s3 = st.columns(3)
        with s1:
            target_tkr = st.selectbox(
                "Target Corporate Issuer",
                equity_choices,
                index=equity_choices.index("IREN") if "IREN" in equity_choices else 0,
                key="dl_rc_target_tkr",
            )
            scen_label = st.text_input("Scenario Name", value="Margin & Rate Downside Stress", key="dl_rc_label")
        with s2:
            prof = COMPANY_PROFILES.get(target_tkr)
            default_gm = float(round(prof["base_assumptions"]["gross_margin"] * 100.0, 2)) if prof else 50.0
            use_gm = st.checkbox("Override Gross Margin (%)", value=True, key="dl_rc_use_gm")
            gm_pct = st.number_input("Gross Margin Override (%)", 5.0, 95.0, max(5.0, default_gm - 5.0), 1.0, key="dl_rc_gm", disabled=not use_gm)
            rev_shift = st.number_input("Revenue Growth Shift (pp)", -40.0, 40.0, 0.0, 1.0, key="dl_rc_rev")
        with s3:
            capex_mult = st.number_input("CapEx Multiplier (x)", 0.5, 3.0, 1.0, 0.05, key="dl_rc_capex")
            dgs10_bps = st.number_input("10Y Treasury Shift (bps)", -300, 300, 50, 25, key="dl_rc_bps")
            eq_shock = st.number_input("Broader Equity Shock (%)", -60.0, 60.0, 0.0, 2.5, key="dl_rc_eq")

        if st.button("Run Integrated Stress Test", type="primary", key="dl_rc_run_btn"):
            scen = ScenarioDefinition(
                scenario_id=f"STRESS-{target_tkr}",
                label=scen_label.strip() or f"{target_tkr} Stress",
                target_ticker=target_tkr,
                gross_margin_override=(gm_pct / 100.0) if use_gm else None,
                revenue_growth_shift_pp=float(rev_shift),
                capex_multiplier=float(capex_mult),
                dgs10_shift_bps=float(dgs10_bps),
                equity_market_shock_pct=float(eq_shock) / 100.0,
            )
            st.session_state["last_stress_scenario"] = scen
            st.session_state["last_stress_result"] = run_corporate_to_portfolio_stress(portfolio, scen)

    stress_res = st.session_state.get("last_stress_result")
    stress_scen = st.session_state.get("last_stress_scenario")
    if not stress_res:
        render_empty_state("No Stress Test Evaluated Yet", "Run a corporate-to-portfolio scenario above (or confirm an AI 10-K scenario in Investment Research).")
        return

    if not stress_res.get("corporate_validation_passed"):
        render_refusal_panel(
            f"Corporate Stress Refused ({stress_res.get('target_ticker')}) — Status: {stress_res.get('portfolio_scenario_status')}",
            stress_res.get("corporate_error", "Corporate valuation failed eligibility checks."),
            detail=stress_res.get("methodology_note", ""),
        )
        render_mandate_table(stress_res["mandate_evaluation"])
        return

    render_kpi_row(
        [
            {"label": "Pre-Stress Value", "value": fmt_currency(stress_res["portfolio_pre_value"], 0), "tone": "info"},
            {"label": "Post-Stress Value", "value": fmt_currency(stress_res["portfolio_post_stress_value"], 0), "sub": fmt_currency(stress_res["portfolio_dollar_impact"], 0, signed=True), "tone": "fail" if stress_res["portfolio_dollar_impact"] < 0 else "pass"},
            {"label": "Portfolio Impact", "value": fmt_pct(stress_res["portfolio_pct_impact"], signed=True), "sub": f"{stress_res['target_ticker']} shock: {fmt_pct(stress_res['stock_valuation_convergence_shock_pct'], signed=True)}", "tone": "fail" if stress_res["portfolio_pct_impact"] < 0 else "pass"},
            {"label": f"{stress_res['target_ticker']} Stressed DCF", "value": fmt_currency(stress_res["corporate_shocked_price_floor"], 2), "sub": f"Base DCF: {fmt_currency(stress_res['corporate_base_dcf_vps'], 2)} | Price: {fmt_currency(stress_res['actual_market_price'], 2)}", "tone": "muted"},
        ]
    )

    c_str, c_tbl = st.columns([1.05, 1.0])
    with c_str:
        st.plotly_chart(chart_stress_impacts(stress_res), use_container_width=True)
    with c_tbl:
        imp_df = pd.DataFrame(
            [
                {
                    "Ticker": row["ticker"],
                    "Pre Value": fmt_currency(row["pre_value"], 0),
                    "Shock %": fmt_pct(row["shock_pct"], signed=True),
                    "Dollar Impact": fmt_currency(row["dollar_impact"], 0, signed=True),
                    "Transmission": row["assumption"],
                }
                for row in stress_res.get("position_impacts", [])
            ]
        )
        st.dataframe(imp_df, use_container_width=True, hide_index=True)

    st.caption(stress_res.get("methodology_note", ""))
    impact = st.session_state.get("last_trade_impact")
    if impact and stress_scen:
        comp = compare_pre_post_trade_stress(impact.pre_portfolio, impact.post_portfolio, stress_scen)
        st.info(
            f"Incremental impact of simulated trade under this stress scenario: "
            f"{fmt_currency(comp['incremental_stress_dollar_impact'], 0, signed=True)} ({fmt_pp(comp['incremental_stress_pct_impact'])})."
        )

    with st.expander("Mandate Status Under Stressed Portfolio", expanded=False):
        render_mandate_table(stress_res["mandate_evaluation"])

    st.divider()
    st.subheader("AI Risk & Stress Interpretation")
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Explain Stress Test with AI", type="primary", key="dl_rc_ai_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Synthesizing corporate-to-portfolio transmission and rate sensitivities..."):
                st.session_state["ai_results"]["stress_analysis"] = generate_stress_analysis(portfolio, stress_scen, stress_res)
        finally:
            st.session_state["ai_in_flight"] = False

    sa = st.session_state["ai_results"].get("stress_analysis")
    if sa:
        render_ai_status_header(sa, is_stale=get_slot_staleness("stress_analysis"))
        parsed = sa["envelope"].parsed_json if sa.get("envelope") else None
        if parsed:
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("**Risk Drivers Summary**")
                render_safe_md(parsed.get("risk_drivers_summary", ""))
                st.markdown("**Corporate-to-Portfolio Transmission**")
                render_safe_md(parsed.get("corporate_to_portfolio_transmission", ""))
                st.markdown("**Plain-English Takeaway**")
                render_safe_md(parsed.get("beginner_takeaway", ""))
            with col_b:
                st.markdown("**Interest-Rate Sensitivity**")
                render_safe_md(parsed.get("interest_rate_sensitivity", ""))
                st.markdown("**Binding Constraints**")
                render_safe_md(str(parsed.get("binding_mandate_constraints", "")))
                st.markdown("**Reversal Conditions**")
                render_safe_md(str(parsed.get("reversal_conditions", "")))
        else:
            render_manual_protocol_fallback(sa, "dl_stress_analysis")


def _render_critical_review_workflow(portfolio) -> None:
    trade_imp = st.session_state.get("last_trade_impact")
    stress_res = st.session_state.get("last_stress_result")
    st.caption(
        f"Attached Session Evidence — Simulated Trade: {'Yes (' + trade_imp.action + ' ' + trade_imp.ticker + ')' if trade_imp else 'None'} | "
        f"Stress Test: {'Yes (' + stress_res.get('target_ticker', '') + ')' if stress_res else 'None'}"
    )
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Run Critical Contradiction & Risk Review", type="primary", key="dl_cr_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Challenging bullish CAPM/DCF assumptions against SEC disclosures and mandate limits..."):
                st.session_state["ai_results"]["critical_review"] = generate_critical_review(
                    portfolio, trade_impact=trade_imp, stress_result=stress_res
                )
        finally:
            st.session_state["ai_in_flight"] = False

    cr = st.session_state["ai_results"].get("critical_review")
    if not cr:
        render_empty_state(
            "No Critical Review Generated Yet",
            "Run Critical Contradiction & Risk Review above to audit tensions between forward optimism, intrinsic value gaps, and portfolio restrictions.",
        )
        return

    render_ai_status_header(cr, is_stale=get_slot_staleness("critical_review"))
    parsed = cr["envelope"].parsed_json if cr.get("envelope") else None
    if not parsed:
        render_manual_protocol_fallback(cr, "dl_critical_review")
        return

    st.markdown("**Overall Critical Stance**")
    render_safe_md(parsed.get("overall_critical_stance", ""))

    contras = parsed.get("identified_contradictions", [])
    if contras:
        st.markdown("**Identified Contradictions & Conflicting Evidence**")
        rows = []
        for c in contras:
            if isinstance(c, dict):
                rows.append(
                    {
                        "Tension / Issue": c.get("title", ""),
                        "Side A Evidence": c.get("side_a_evidence", ""),
                        "Side B Evidence": c.get("side_b_evidence", ""),
                        "Resolution Needed": c.get("resolution_needed", ""),
                    }
                )
            else:
                rows.append({"Tension / Issue": str(c), "Side A Evidence": "", "Side B Evidence": "", "Resolution Needed": ""})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Thesis Challenges**")
        for ch in parsed.get("thesis_challenges", []):
            render_safe_md(f"- {ch}")
    with c2:
        st.markdown("**Mandatory Guardrail Summary**")
        render_safe_md(parsed.get("mandatory_guardrail_summary", ""))


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)

    render_eyebrow_header(
        "Scenario & Transaction Analysis",
        "Decision Lab",
        "Test hypothetical trades, transmit corporate shocks through intrinsic value, and audit critical thesis contradictions.",
        badges=[(f"Active Portfolio: {portfolio.name}", "info")],
    )

    active_wf = st.session_state.get("decision_lab_workflow", WORKFLOWS[0])
    if active_wf not in WORKFLOWS:
        active_wf = WORKFLOWS[0]

    w_cols = st.columns(3)
    for col, wf in zip(w_cols, WORKFLOWS):
        with col:
            is_sel = wf == active_wf
            if st.button(wf, key=f"dl_wf_{wf}", type="primary" if is_sel else "secondary", use_container_width=True):
                st.session_state["decision_lab_workflow"] = wf
                st.rerun()

    st.divider()
    if active_wf == WORKFLOWS[0]:
        _render_trade_workflow(portfolio, analytics)
    elif active_wf == WORKFLOWS[1]:
        _render_stress_workflow(portfolio, analytics)
    else:
        _render_critical_review_workflow(portfolio)
