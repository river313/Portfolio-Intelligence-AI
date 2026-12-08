"""
ui/pages/trade_simulator.py — Interactive Portfolio Transaction & Rebalance Simulator
"""

from __future__ import annotations

import streamlit as st

from ai.trade_analyst import generate_trade_analysis
from core.portfolio_engine import analyze_portfolio
from core.trade_simulator import simulate_trade
from core.universe import ALL_MARKET_TICKERS, UNIVERSE
from ui.charts import chart_before_after_weights
from ui.components import (
    render_ai_status_header,
    render_before_after_comparison,
    render_empty_state,
    render_kpi_row,
    render_mandate_table,
    render_manual_protocol_fallback,
    render_page_header,
)
from ui.formatting import fmt_currency, fmt_pct, fmt_pp, fmt_ratio, fmt_shares
from ui.state import get_slot_staleness, set_active_portfolio


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    held_tickers = [h.ticker for h in portfolio.holdings if h.quantity > 0]

    render_page_header(
        "Trade Simulator",
        "Test buy, sell, increase, decrease, or full rebalance scenarios with cash-conservation and mandate enforcement before acting.",
        badges=[(f"Transaction Cost Assumption: {portfolio.constraints.transaction_cost_bps:.1f} bps", "info")],
    )

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.0, 1.0, 1.0, 1.2])
        with c1:
            action = st.selectbox("Action", ["BUY", "SELL", "INCREASE", "REDUCE", "REBALANCE"], key="ts_action")
        with c2:
            ticker_options = held_tickers if action in {"SELL", "REDUCE"} and held_tickers else ALL_MARKET_TICKERS
            ticker = st.selectbox("Security", ticker_options, key="ts_ticker", disabled=(action == "REBALANCE"))
        with c3:
            amt_mode = st.selectbox("Input Unit", ["dollars", "shares"], key="ts_mode", disabled=(action == "REBALANCE"))
        with c4:
            amt_val = st.number_input(
                "Dollars ($)" if amt_mode == "dollars" else "Shares",
                min_value=1.0,
                max_value=500_000_000.0,
                value=50_000.0 if amt_mode == "dollars" else 100.0,
                step=1000.0 if amt_mode == "dollars" else 10.0,
                key="ts_amount",
                disabled=(action == "REBALANCE"),
            )

        funding_source = "CASH"
        funding_ticker = None
        rebalance_weights = None

        if action in {"BUY", "INCREASE"}:
            f1, f2 = st.columns(2)
            with f1:
                funding_source = st.selectbox("Funding Source", ["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"], key="ts_fund_src")
            with f2:
                sell_choices = [t for t in held_tickers if t != ticker]
                if funding_source == "SELL_HOLDING":
                    funding_ticker = st.selectbox("Sell Which Holding to Fund?", sell_choices or ["No other holding"], key="ts_fund_tkr")
        elif action == "REBALANCE":
            st.caption("Target Rebalance Weights (%) across assets and CASH:")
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
                        key=f"ts_reb_{t}",
                    )
                    rebalance_weights[t] = w_val / 100.0

        if st.button("Simulate Trade Impact", type="primary", key="ts_run_btn"):
            try:
                if action in {"BUY", "INCREASE"} and funding_source == "SELL_HOLDING" and (not held_tickers or funding_ticker == "No other holding"):
                    st.error("No distinct existing holding available to sell as a funding source.")
                else:
                    clean_reb = None
                    if action == "REBALANCE" and rebalance_weights:
                        tot_w = sum(rebalance_weights.values())
                        if tot_w <= 0:
                            raise ValueError("Rebalance weights must be strictly positive.")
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
                    st.success("Trade simulation completed and cash-reconciled.")
            except Exception as exc:
                st.error(f"Simulation rejected: {exc}")

    impact = st.session_state.get("last_trade_impact")
    if not impact:
        render_empty_state(
            "No Trade Simulated Yet",
            "Select an action above and click 'Simulate Trade Impact' to preview pre/post portfolio risk, return, and mandate compliance.",
        )
        return

    deltas = impact.deltas
    cash_w_delta = impact.post_analytics["cash_weight_pct"] - impact.pre_analytics["cash_weight_pct"]
    eq_w_delta = impact.post_analytics["equity_weight_pct"] - impact.pre_analytics["equity_weight_pct"]
    render_kpi_row(
        [
            {"label": "Executed Dollar Size", "value": fmt_currency(impact.executed_dollars, 0), "sub": f"{fmt_shares(impact.executed_shares, 2)} shares @ {fmt_currency(impact.execution_unadjusted_price, 2)}", "tone": "info"},
            {"label": "Expected Return Shift", "value": fmt_pp(deltas["net_expected_return_pp"]), "sub": f"Post: {fmt_pct(impact.post_analytics['modeled_forward']['net_expected_return_pct'])}", "tone": "pass" if deltas["net_expected_return_pp"] >= 0 else "warn"},
            {"label": "Volatility Shift", "value": fmt_pp(deltas["volatility_pp"]), "sub": f"Post: {fmt_pct(impact.post_analytics['modeled_forward']['annualized_volatility_pct'])}", "tone": "pass" if deltas["volatility_pp"] <= 0 else "warn"},
            {"label": "Turnover & Friction", "value": fmt_pct(impact.turnover_pct), "sub": f"Tx Cost: {fmt_currency(impact.transaction_cost_usd, 2)} | Cash Recon: {'OK' if impact.reconciliation_ok else 'ERR'}", "tone": "pass" if impact.reconciliation_ok else "fail"},
        ]
    )

    c_chart, c_tbl = st.columns([1.05, 1.0])
    with c_chart:
        st.plotly_chart(chart_before_after_weights(impact.pre_analytics, impact.post_analytics), use_container_width=True)
    with c_tbl:
        pre_f = impact.pre_analytics["modeled_forward"]
        post_f = impact.post_analytics["modeled_forward"]
        rows = [
            {"Metric": "Total Portfolio Value", "Before": fmt_currency(impact.pre_analytics["total_value"], 0), "After": fmt_currency(impact.post_analytics["total_value"], 0), "Change": fmt_currency(deltas["total_value_usd"], 0, signed=True)},
            {"Metric": "Cash Weight", "Before": fmt_pct(impact.pre_analytics["cash_weight_pct"]), "After": fmt_pct(impact.post_analytics["cash_weight_pct"]), "Change": fmt_pp(cash_w_delta)},
            {"Metric": "Equity Weight", "Before": fmt_pct(impact.pre_analytics["equity_weight_pct"]), "After": fmt_pct(impact.post_analytics["equity_weight_pct"]), "Change": fmt_pp(eq_w_delta)},
            {"Metric": "Net Expected Return", "Before": fmt_pct(pre_f["net_expected_return_pct"]), "After": fmt_pct(post_f["net_expected_return_pct"]), "Change": fmt_pp(deltas["net_expected_return_pp"])},
            {"Metric": "Annualized Volatility", "Before": fmt_pct(pre_f["annualized_volatility_pct"]), "After": fmt_pct(post_f["annualized_volatility_pct"]), "Change": fmt_pp(deltas["volatility_pp"])},
            {"Metric": "Forward Sharpe", "Before": fmt_ratio(pre_f["forward_sharpe_ratio"]), "After": fmt_ratio(post_f["forward_sharpe_ratio"]), "Change": f"{deltas['forward_sharpe_delta']:+.3f}"},
            {"Metric": "Max Direct Issuer", "Before": fmt_pct(impact.pre_analytics["max_direct_issuer_pct"]), "After": fmt_pct(impact.post_analytics["max_direct_issuer_pct"]), "Change": fmt_pp(deltas["max_direct_issuer_pp"])},
        ]
        render_before_after_comparison(rows)

    st.caption(
        f"Simulated Only — Action: {impact.action} {impact.ticker} ({impact.funding_source}). "
        f"Cash reconciliation error: {fmt_currency(impact.reconciliation_error_usd, 4)}."
    )

    if st.button("Apply Simulated Trade to Active Portfolio", key="ts_commit_trade_btn"):
        set_active_portfolio(impact.post_portfolio)
        st.success("Simulated portfolio state committed as active portfolio.")
        st.rerun()

    st.divider()
    st.subheader("Post-Trade Mandate Impact")
    render_mandate_table(impact.post_mandate)

    st.divider()
    st.subheader("AI Trade Decision Evaluation")
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Generate AI Trade Evaluation", type="primary", key="ts_ai_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Evaluating pre/post trade risk-return tradeoffs, DCF value gap, and policy impacts..."):
                res = generate_trade_analysis(impact, active_portfolio=portfolio)
                st.session_state["ai_results"]["trade_analysis"] = res
        finally:
            st.session_state["ai_in_flight"] = False

    ta = st.session_state["ai_results"].get("trade_analysis")
    if ta:
        render_ai_status_header(ta, is_stale=get_slot_staleness("trade_analysis"))
        parsed = ta["envelope"].parsed_json if ta.get("envelope") else None
        if parsed:
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("**Plain-English Trade Summary**")
                st.write(parsed.get("beginner_summary", ""))
                st.markdown("**Corporate Valuation Considerations**")
                st.write(parsed.get("corporate_valuation_considerations", ""))
            with col_b:
                st.markdown("**Institutional Trade Analysis**")
                st.write(parsed.get("professional_analysis", ""))
                st.markdown("**Mandate & Risk Tradeoff**")
                st.write(parsed.get("mandate_and_risk_tradeoff", ""))
            st.info(f"Unconditional Improvement? {parsed.get('is_unconditional_improvement', False)} — {parsed.get('metric_changes_explained', '')}")
        else:
            render_manual_protocol_fallback(ta, "trade_analysis")
