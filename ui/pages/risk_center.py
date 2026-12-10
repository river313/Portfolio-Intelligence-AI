"""
ui/pages/risk_center.py — Portfolio Risk Analytics & Corporate-to-Portfolio Stress Testing
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.risk_analyst import generate_stress_analysis
from core.corporate_dcf import COMPANY_PROFILES
from core.models import ScenarioDefinition
from core.portfolio_engine import analyze_portfolio
from core.scenario_bridge import (
    compare_pre_post_trade_stress,
    run_corporate_to_portfolio_stress,
)
from core.universe import ALL_MARKET_TICKERS, UNIVERSE
from ui.charts import (
    chart_correlation_heatmap,
    chart_stress_impacts,
    chart_weight_vs_risk_contribution,
)
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_kpi_row,
    render_mandate_table,
    render_manual_protocol_fallback,
    render_page_header,
    render_refusal_panel,
)
from ui.formatting import fmt_currency, fmt_pct, fmt_pp, fmt_ratio
from ui.state import get_slot_staleness


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    pdr = analytics["parametric_downside_risk"]
    hist = analytics["historical_trailing"]

    render_page_header(
        "Risk Center & Stress Testing",
        "Portfolio variance decomposition, correlation dynamics, and corporate-to-portfolio scenario stress.",
        badges=[(f"Liquidable Cushion: {fmt_pct(analytics['liquid_within_window_pct'])}", "info")],
    )

    render_kpi_row(
        [
            {"label": "Annualized Volatility", "value": fmt_pct(analytics["modeled_forward"]["annualized_volatility_pct"]), "sub": "Covariance-modeled", "tone": "info"},
            {"label": "1-Year 95% Parametric VaR", "value": fmt_pct(pdr["one_year_95_var_pct"]), "sub": f"5th Percentile Return: {fmt_pct(pdr['fifth_percentile_net_return_pct'])}", "tone": "warn"},
            {"label": "Prob(Loss > Threshold)", "value": fmt_pct(pdr["prob_loss_exceeding_threshold_pct"]), "sub": f"Alert threshold: >{portfolio.constraints.downside_alert_pct:.1f}%", "tone": "muted"},
            {"label": "60M Historical Max Drawdown", "value": fmt_pct(hist["historical_max_drawdown_pct"]), "sub": f"Benchmark Beta: {fmt_ratio(hist['portfolio_beta_vs_benchmark'])}", "tone": "muted"},
        ]
    )

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(chart_weight_vs_risk_contribution(analytics), use_container_width=True)
    with c2:
        st.plotly_chart(chart_correlation_heatmap(analytics), use_container_width=True)

    st.divider()
    st.subheader("Integrated Corporate-to-Portfolio Stress Test")
    st.caption("Evaluate how corporate margin, growth, CapEx, rate, and equity shocks propagate through DCF intrinsic value into portfolio value and policy compliance.")

    with st.container(border=True):
        equity_choices = [t for t in ALL_MARKET_TICKERS if UNIVERSE[t].asset_class == "equity"]
        s1, s2, s3 = st.columns(3)
        with s1:
            target_tkr = st.selectbox(
                "Target Corporate Issuer",
                equity_choices,
                index=equity_choices.index("IREN") if "IREN" in equity_choices else 0,
                key="rc_target_tkr",
            )
            scen_label = st.text_input("Scenario Label", value="Margin & Rate Downside Stress", key="rc_scen_label")
        with s2:
            prof = COMPANY_PROFILES.get(target_tkr)
            default_gm = float(round(prof["base_assumptions"]["gross_margin"] * 100.0, 2)) if prof else 50.0
            use_gm_ovr = st.checkbox("Override Gross Margin (%)", value=True, key="rc_use_gm")
            gm_pct = st.number_input("Gross Margin Override (%)", 5.0, 95.0, max(5.0, default_gm - 10.0), 1.0, key="rc_gm_pct", disabled=not use_gm_ovr)
            rev_shift = st.number_input("Revenue Growth Shift (pp)", -40.0, 40.0, -5.0, 1.0, key="rc_rev_shift")
        with s3:
            capex_mult = st.number_input("CapEx Multiplier (x)", 0.5, 3.0, 1.15, 0.05, key="rc_capex_mult")
            dgs10_bps = st.number_input("10Y Treasury Shift (bps)", -300, 300, 100, 25, key="rc_dgs10_bps")
            eq_shock = st.number_input("Broader Equity Market Shock (%)", -60.0, 60.0, 0.0, 2.5, key="rc_eq_shock")

        if st.button("Run Integrated Stress Test", type="primary", key="rc_run_stress_btn"):
            scen = ScenarioDefinition(
                scenario_id=f"STRESS-{target_tkr}",
                label=scen_label.strip() or f"{target_tkr} Stress",
                target_ticker=target_tkr,
                gross_margin_override=(gm_pct / 100.0) if use_gm_ovr else None,
                revenue_growth_shift_pp=float(rev_shift) / 100.0,
                capex_multiplier=float(capex_mult),
                dgs10_shift_bps=float(dgs10_bps),
                equity_market_shock_pct=float(eq_shock) / 100.0,
            )
            res = run_corporate_to_portfolio_stress(portfolio, scen)
            st.session_state["last_stress_scenario"] = scen
            st.session_state["last_stress_result"] = res

    stress_res = st.session_state.get("last_stress_result")
    stress_scen = st.session_state.get("last_stress_scenario")
    if not stress_res:
        render_empty_state(
            "No Stress Scenario Evaluated Yet",
            "Configure parameters above (or confirm an AI 10-K scenario proposal in Investment Research) to examine corporate-to-portfolio transmission.",
        )
        return

    if not stress_res.get("corporate_validation_passed"):
        render_refusal_panel(
            f"Corporate Stress Refused for {stress_res.get('target_ticker')} — Risk Status: {stress_res.get('portfolio_scenario_status')}",
            stress_res.get("corporate_error", "Corporate valuation failed eligibility checks."),
            detail=stress_res.get("methodology_note", ""),
        )
        render_mandate_table(stress_res["mandate_evaluation"])
        return

    render_kpi_row(
        [
            {"label": "Pre-Stress Portfolio Value", "value": fmt_currency(stress_res["portfolio_pre_value"], 0), "tone": "info"},
            {"label": "Post-Stress Portfolio Value", "value": fmt_currency(stress_res["portfolio_post_stress_value"], 0), "sub": f"Change: {fmt_currency(stress_res['portfolio_dollar_impact'], 0, signed=True)}", "tone": "fail" if stress_res["portfolio_dollar_impact"] < 0 else "pass"},
            {"label": "Portfolio Scenario Impact", "value": fmt_pct(stress_res["portfolio_pct_impact"], signed=True), "sub": f"Target {stress_res['target_ticker']} shock: {fmt_pct(stress_res['stock_valuation_convergence_shock_pct'], signed=True)}", "tone": "fail" if stress_res["portfolio_pct_impact"] < 0 else "pass"},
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
                    "Mechanism": row["assumption"],
                }
                for row in stress_res.get("position_impacts", [])
            ]
        )
        st.dataframe(imp_df, use_container_width=True, hide_index=True)

    st.caption(stress_res.get("methodology_note", ""))
    render_mandate_table(stress_res["mandate_evaluation"])

    impact = st.session_state.get("last_trade_impact")
    if impact and stress_scen:
        st.subheader("Incremental Trade Stress Impact Comparison")
        comp = compare_pre_post_trade_stress(impact.pre_portfolio, impact.post_portfolio, stress_scen)
        st.info(
            f"Relative to Pre-Trade, executing the simulated trade shifts scenario dollar impact by "
            f"{fmt_currency(comp['incremental_stress_dollar_impact'], 0, signed=True)} "
            f"({fmt_pp(comp['incremental_stress_pct_impact'])})."
        )

    st.divider()
    st.subheader("AI Risk & Stress Analyst Interpretation")
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Generate AI Stress Analysis", type="primary", key="rc_ai_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Synthesizing corporate-to-portfolio transmission channels and binding policy constraints..."):
                res = generate_stress_analysis(portfolio, stress_scen, stress_res)
                st.session_state["ai_results"]["stress_analysis"] = res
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
                st.write(parsed.get("risk_drivers_summary", ""))
                st.markdown("**Corporate-to-Portfolio Transmission**")
                st.write(parsed.get("corporate_to_portfolio_transmission", ""))
                st.markdown("**Beginner Takeaway**")
                st.info(parsed.get("beginner_takeaway", ""))
            with col_b:
                st.markdown("**Interest-Rate & Duration Sensitivity**")
                st.write(parsed.get("interest_rate_sensitivity", ""))
                st.markdown("**Binding Mandate Constraints**")
                st.write(parsed.get("binding_mandate_constraints", ""))
                st.markdown("**What Would Reverse This Assessment?**")
                st.write(parsed.get("reversal_conditions", ""))
        else:
            render_manual_protocol_fallback(sa, "stress_analysis")
