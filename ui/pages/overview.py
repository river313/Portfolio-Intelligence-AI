"""
ui/pages/overview.py — Executive Overview Workspace
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.portfolio_analyst import generate_portfolio_analysis
from core.mandate_engine import evaluate_mandate
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from ui.charts import (
    chart_asset_class_allocation,
    chart_historical_performance,
    chart_portfolio_allocation,
)
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_page_header,
)
from ui.formatting import fmt_bps, fmt_currency, fmt_pct, fmt_ratio, fmt_shares
from ui.state import get_slot_staleness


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

    render_page_header(
        "Portfolio Overview",
        f"{portfolio.name} ({portfolio.portfolio_id}) — As-Of Cutoff {portfolio.as_of_date}",
        badges=[
            (f"Mandate: {portfolio.constraints.preset_name}", "info"),
            (verdict, verdict_tone),
        ],
    )

    fwd = analytics["modeled_forward"]
    hist = analytics["historical_trailing"]
    pdr = analytics["parametric_downside_risk"]

    render_kpi_row(
        [
            {
                "label": "Total Portfolio Value",
                "value": fmt_currency(analytics["total_value"], 0),
                "sub": f"Cash & Liquidity Cushion: {fmt_pct(analytics['cash_weight_pct'])}",
                "tone": "info",
            },
            {
                "label": "Modeled Net Expected Return",
                "value": fmt_pct(fwd["net_expected_return_pct"]),
                "sub": f"Gross {fmt_pct(fwd['gross_expected_return_pct'])} less {fmt_bps(fwd['total_fee_drag_bps'])} fees",
                "tone": "pass" if fwd["net_expected_return_pct"] >= (portfolio.constraints.target_net_return_pct or 0.0) else "warn",
            },
            {
                "label": "Annualized Volatility",
                "value": fmt_pct(fwd["annualized_volatility_pct"]),
                "sub": f"Forward Sharpe: {fmt_ratio(fwd['forward_sharpe_ratio'])} | 95% VaR: {fmt_pct(pdr['one_year_95_var_pct'])}",
                "tone": "muted",
            },
            {
                "label": "Mandate Status",
                "value": "COMPLIANT" if mandate["mandatory_compliant"] else "BREACH",
                "sub": f"Mandatory failures: {len(mandate['mandatory_failures'])} | Max Issuer: {fmt_pct(analytics['max_direct_issuer_pct'])}",
                "tone": "pass" if mandate["mandatory_compliant"] else "fail",
            },
        ]
    )

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
    with c2:
        st.plotly_chart(chart_asset_class_allocation(analytics), use_container_width=True)

    series = compute_portfolio_historical_series(portfolio)
    st.plotly_chart(chart_historical_performance(series), use_container_width=True)
    if series.get("available"):
        st.caption(
            f"Trailing 60M Historical (constant-weight rebalanced back-test vs {hist['benchmark_ticker']}): "
            f"CAGR {fmt_pct(hist['historical_cagr_pct'])}, "
            f"Max Drawdown {fmt_pct(hist['historical_max_drawdown_pct'])}, "
            f"Beta {fmt_ratio(hist['portfolio_beta_vs_benchmark'])}. Historical results are NOT forward return guarantees."
        )

    col_left, col_right = st.columns([1.25, 1.0])
    with col_left:
        st.subheader("Current Portfolio Positions")
        rows = []
        for pos in analytics["positions"]:
            rows.append(
                {
                    "Ticker": pos["ticker"],
                    "Asset Class": pos["asset_class"],
                    "Sector": pos["sector"],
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
                "Asset Class": "cash",
                "Sector": "Cash & Equivalents",
                "Shares": "—",
                "Price": "$1.00",
                "Market Value": fmt_currency(analytics["cash_balance"], 0),
                "Weight": fmt_pct(analytics["cash_weight_pct"]),
                "Risk Contrib": "0.00%",
            }
        )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with col_right:
        st.subheader("AI Portfolio Intelligence Brief")
        btn_disabled = bool(st.session_state.get("ai_in_flight", False))
        if st.button("Generate AI Portfolio Brief", key="overview_gen_ai_btn", type="primary", disabled=btn_disabled):
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Evaluating portfolio structure, CAPM assumptions, and mandate compliance..."):
                    res = generate_portfolio_analysis(portfolio)
                    st.session_state["ai_results"]["portfolio_analysis"] = res
            finally:
                st.session_state["ai_in_flight"] = False

        pa = st.session_state["ai_results"].get("portfolio_analysis")
        if pa:
            is_stale = get_slot_staleness("portfolio_analysis")
            render_ai_status_header(pa, is_stale=is_stale)
            parsed = pa["envelope"].parsed_json if pa.get("envelope") else None
            if parsed:
                st.markdown("**Plain-English Summary**")
                st.write(parsed.get("beginner_summary", ""))
                st.markdown("**Mandate Assessment**")
                st.write(parsed.get("mandate_assessment", ""))
                drivers = parsed.get("concentration_and_risk_drivers", [])
                if drivers:
                    st.markdown("**Key Concentration & Risk Drivers**")
                    for item in drivers:
                        st.markdown(f"- {item}")
            else:
                render_manual_protocol_fallback(pa, "overview_pa")
        else:
            render_empty_state(
                "No AI Brief Generated Yet",
                "Click 'Generate AI Portfolio Brief' above or open the AI Assistant section for full analysis and interactive Q&A.",
            )
