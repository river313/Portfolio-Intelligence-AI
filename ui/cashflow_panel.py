"""
ui/cashflow_panel.py — Reusable Interactive Cash-Flow & Withdrawal Sensitivity Panel

Shared cleanly between the inline AI Workspace conversational workflow and
Decision Lab -> Withdrawals & Cash Flows so deterministic engine results,
before-and-after reconciliations, sensitivity tables, and validated AI
explanations share a single authoritative UI implementation.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st

from ai.client import get_ai_config
from ai.portfolio_analyst import explain_cash_flow_impact
from core.trade_simulator import run_withdrawal_sensitivity_table, simulate_cash_flow
from core.universe import UNIVERSE
from ui.charts import chart_before_after_weights, chart_withdrawal_sensitivity
from ui.components import render_ai_status_header, render_kpi_row, render_mandate_table, render_safe_md
from ui.formatting import fmt_currency, fmt_pct, fmt_pp
from ui.state import get_active_signature, set_active_portfolio


WITHDRAWAL_METHOD_LABELS = {
    "PROPORTIONAL": "Proportional liquidation across all holdings & cash",
    "CASH_FIRST": "Use available cash first, then liquidate holdings proportionally",
    "SELECTED": "Select specific holdings and liquidation amounts",
}

CONTRIBUTION_METHOD_LABELS = {
    "CASH": "Retain contributed cash in Cash balance",
    "PROPORTIONAL": "Allocate proportionally at current portfolio weights",
    "SELECTED": "Allocate across selected securities",
}


def render_cashflow_panel(
    portfolio: Any,
    prefill: Optional[Dict[str, Any]] = None,
    key_prefix: str = "cf",
    allow_inline_ai: bool = True,
) -> None:
    """Render cash-flow clarification, deterministic execution, sensitivity table, and AI summary."""
    pre = prefill or {}
    default_flow = str(pre.get("flow_type") or "WITHDRAWAL").upper()
    if default_flow not in ("WITHDRAWAL", "CONTRIBUTION"):
        default_flow = "WITHDRAWAL"
    default_amt = min(50_000_000.0, max(1.0, float(pre.get("amount") or (250_000.0 if default_flow == "WITHDRAWAL" else 100_000.0))))

    if pre.get("clarification_needed") and pre.get("clarification_question"):
        st.info(f"**Clarification needed before calculation:** {pre['clarification_question']}")

    c1, c2 = st.columns([1.0, 1.0])
    with c1:
        flow_type = st.radio(
            "Cash Flow Type",
            options=["WITHDRAWAL", "CONTRIBUTION"],
            index=0 if default_flow == "WITHDRAWAL" else 1,
            horizontal=True,
            key=f"{key_prefix}_flow_type",
        )
    with c2:
        amount = st.number_input(
            "External Cash Flow Amount ($)",
            min_value=1.0,
            max_value=50_000_000.0,
            value=max(1.0, default_amt),
            step=10_000.0,
            key=f"{key_prefix}_amount",
        )

    if flow_type == "WITHDRAWAL":
        method_keys = ["PROPORTIONAL", "CASH_FIRST", "SELECTED"]
        pref_m = pre.get("funding_method") if pre.get("funding_method") in method_keys else "PROPORTIONAL"
        funding_method = st.radio(
            "Funding / Liquidation Methodology",
            options=method_keys,
            index=method_keys.index(pref_m),
            format_func=lambda k: WITHDRAWAL_METHOD_LABELS[k],
            key=f"{key_prefix}_w_method",
        )
    else:
        method_keys = ["CASH", "PROPORTIONAL", "SELECTED"]
        pref_m = pre.get("funding_method") if pre.get("funding_method") in method_keys else "PROPORTIONAL"
        funding_method = st.radio(
            "Contribution Allocation Methodology",
            options=method_keys,
            index=method_keys.index(pref_m),
            format_func=lambda k: CONTRIBUTION_METHOD_LABELS[k],
            key=f"{key_prefix}_c_method",
        )

    selected_amounts: Optional[Dict[str, float]] = None
    if funding_method == "SELECTED":
        st.caption(
            f"Enter dollar breakdown across CASH / securities summing exactly to ${float(amount):,.2f}."
        )
        choices = ["CASH"] + [h.ticker for h in portfolio.holdings]
        if flow_type == "CONTRIBUTION":
            for t in UNIVERSE:
                if t not in choices:
                    choices.append(t)
        selected_amounts = {}
        cols = st.columns(min(4, max(2, len(choices))))
        for idx, tk in enumerate(choices):
            with cols[idx % len(cols)]:
                default_split = float(amount) if idx == 0 else 0.0
                val = st.number_input(
                    f"{tk} ($)",
                    min_value=0.0,
                    max_value=float(amount) * 2.0,
                    value=default_split,
                    step=5_000.0,
                    key=f"{key_prefix}_sel_{flow_type}_{tk}",
                )
                if val > 0:
                    selected_amounts[tk] = float(val)
        split_sum = sum(selected_amounts.values())
        diff = float(amount) - split_sum
        if abs(diff) > 0.05:
            st.warning(f"Selected breakdown sums to ${split_sum:,.2f} (difference vs. ${float(amount):,.2f}: ${diff:+,.2f}).")

    st.caption(
        "External cash flows do NOT alter the active portfolio automatically. "
        "Confirm below to compute exact deterministic results and AI interpretation."
    )
    b1, b2, b3 = st.columns([1.4, 1.1, 0.9])
    with b1:
        run_full = st.button(
            "Confirm & Calculate Impact",
            type="primary",
            key=f"{key_prefix}_run_full",
            use_container_width=True,
            disabled=bool(st.session_state.get("ai_in_flight", False)),
        )
    with b2:
        run_det = st.button(
            "Calculate Only (No AI)",
            key=f"{key_prefix}_run_det",
            use_container_width=True,
        )
    with b3:
        with_ai = st.checkbox("Include AI explanation", value=allow_inline_ai and get_ai_config()["api_key_configured"], key=f"{key_prefix}_with_ai")

    if run_full or run_det:
        try:
            imp = simulate_cash_flow(
                portfolio=portfolio,
                flow_type=flow_type,
                amount=float(amount),
                funding_method=funding_method,
                selected_amounts=selected_amounts,
            )
            st.session_state["last_cashflow_impact"] = imp
            if flow_type == "WITHDRAWAL":
                sens_method = funding_method if funding_method in ("PROPORTIONAL", "CASH_FIRST") else "PROPORTIONAL"
                sens_rows = run_withdrawal_sensitivity_table(
                    portfolio=portfolio,
                    amounts=(50_000.0, 100_000.0, 250_000.0, 500_000.0),
                    funding_method=sens_method,
                )
                st.session_state["last_withdrawal_sens"] = {
                    "rows": sens_rows,
                    "method": sens_method,
                    "requested_method": funding_method,
                }
            else:
                st.session_state["last_withdrawal_sens"] = None

            if run_full and with_ai:
                st.session_state["ai_in_flight"] = True
                try:
                    with st.spinner("Generating validated AI explanation from engine results..."):
                        sens_payload = (st.session_state.get("last_withdrawal_sens") or {}).get("rows")
                        ai_res = explain_cash_flow_impact(portfolio, imp, sensitivity_rows=sens_payload)
                        st.session_state["ai_results"]["cashflow_explanation"] = ai_res
                finally:
                    st.session_state["ai_in_flight"] = False
        except Exception as exc:
            st.error(f"Cash-flow simulation validation error: {exc}")

    imp = st.session_state.get("last_cashflow_impact")
    if imp is None:
        return

    st.divider()
    flow_verb = "Withdrawal" if imp.flow_type == "WITHDRAWAL" else "Contribution"
    st.info(
        f"**SIMULATED EXTERNAL {flow_verb.upper()} ({imp.funding_method}) — NOT AN INVESTMENT PROFIT/LOSS:** "
        f"Net external flow = {fmt_currency(imp.net_external_cash_flow_usd, 2)} | "
        f"Transaction costs = {fmt_currency(imp.transaction_cost_usd, 2)} | "
        f"Turnover = {imp.turnover_pct:.2f}% | "
        f"Exact Accounting Reconciliation = {'PASS' if imp.reconciliation_ok else 'FAIL'} "
        f"(error ${imp.reconciliation_error_usd:.4f})"
    )

    pre_fwd = imp.pre_analytics["modeled_forward"]
    post_fwd = imp.post_analytics["modeled_forward"]
    pre_var = imp.pre_analytics["parametric_downside_risk"]
    post_var = imp.post_analytics["parametric_downside_risk"]
    d = imp.deltas

    render_kpi_row(
        [
            {
                "label": "Portfolio Value (Post)",
                "value": fmt_currency(imp.post_analytics["total_value"], 2),
                "sub": f"Before: {fmt_currency(imp.pre_analytics['total_value'], 0)} ({fmt_currency(d['total_value_usd'], 2)})",
                "tone": "info",
            },
            {
                "label": "Expected Net Return",
                "value": fmt_pct(post_fwd["net_expected_return_pct"]),
                "sub": f"Delta: {fmt_pp(d['expected_return_pp'])} | Annual Gain: {fmt_currency(post_fwd['expected_annual_dollar_gain'], 0)}",
                "tone": "pass" if d["expected_return_pp"] >= 0 else "warn",
            },
            {
                "label": "Volatility & Sharpe",
                "value": f"{post_fwd['annualized_volatility_pct']:.2f}% | {post_fwd['forward_sharpe_ratio']:.3f}",
                "sub": f"Vol delta: {fmt_pp(d['volatility_pp'])} | Sharpe delta: {d['sharpe_ratio_delta']:+.3f}",
                "tone": "muted",
            },
            {
                "label": "1-Yr 95% Parametric VaR",
                "value": f"{post_var['one_year_95_var_pct']:.2f}% ({fmt_currency(post_var.get('one_year_95_var_usd'), 0)})",
                "sub": f"VaR delta: {fmt_pp(d['var_95_pp'])} | Cash: {fmt_currency(imp.post_analytics['cash_balance'], 0)}",
                "tone": "warn" if d["var_95_pp"] > 0 else "pass",
            },
        ]
    )

    if imp.weights_invariant and imp.flow_type == "WITHDRAWAL":
        st.caption(
            "Proportional liquidation preserves percentage portfolio weights, expected return (%), volatility (%), "
            "Sharpe ratio, and percentage VaR before transaction costs, while reducing invested dollar amounts and "
            "expected annual dollar gain in direct proportion to remaining capital."
        )

    comp_rows = [
        {"Metric": "Total Portfolio Value ($)", "Before": fmt_currency(imp.pre_analytics["total_value"], 2), "After": fmt_currency(imp.post_analytics["total_value"], 2), "Change": fmt_currency(d["total_value_usd"], 2)},
        {"Metric": "Cash Balance ($)", "Before": fmt_currency(imp.pre_analytics["cash_balance"], 2), "After": fmt_currency(imp.post_analytics["cash_balance"], 2), "Change": fmt_currency(d["cash_balance_usd"], 2)},
        {"Metric": "Cash Weight (%)", "Before": fmt_pct(imp.pre_analytics["cash_weight_pct"]), "After": fmt_pct(imp.post_analytics["cash_weight_pct"]), "Change": fmt_pp(imp.post_analytics["cash_weight_pct"] - imp.pre_analytics["cash_weight_pct"])},
        {"Metric": "Expected Annual Net Return (%)", "Before": fmt_pct(pre_fwd["net_expected_return_pct"]), "After": fmt_pct(post_fwd["net_expected_return_pct"]), "Change": fmt_pp(d["expected_return_pp"])},
        {"Metric": "Expected Annual Dollar Gain ($/yr)", "Before": fmt_currency(pre_fwd["expected_annual_dollar_gain"], 0), "After": fmt_currency(post_fwd["expected_annual_dollar_gain"], 0), "Change": fmt_currency(d["expected_dollar_gain_usd"], 0)},
        {"Metric": "Annualized Volatility (%)", "Before": fmt_pct(pre_fwd["annualized_volatility_pct"]), "After": fmt_pct(post_fwd["annualized_volatility_pct"]), "Change": fmt_pp(d["volatility_pp"])},
        {"Metric": "Forward Sharpe Ratio", "Before": f"{pre_fwd['forward_sharpe_ratio']:.3f}", "After": f"{post_fwd['forward_sharpe_ratio']:.3f}", "Change": f"{d['sharpe_ratio_delta']:+.3f}"},
        {"Metric": "1-Year 95% Parametric VaR (%)", "Before": fmt_pct(pre_var["one_year_95_var_pct"]), "After": fmt_pct(post_var["one_year_95_var_pct"]), "Change": fmt_pp(d["var_95_pp"])},
        {"Metric": "1-Year 95% Parametric VaR ($)", "Before": fmt_currency(pre_var.get("one_year_95_var_usd"), 0), "After": fmt_currency(post_var.get("one_year_95_var_usd"), 0), "Change": fmt_currency(d["var_95_usd_delta"], 0)},
    ]
    st.dataframe(pd.DataFrame(comp_rows), use_container_width=True, hide_index=True)

    c_ch, c_act = st.columns([1.2, 1.0])
    with c_ch:
        st.plotly_chart(chart_before_after_weights(imp.pre_analytics, imp.post_analytics), use_container_width=True)
    with c_act:
        st.markdown("**Simulated Liquidation / Allocation Legs**")
        if imp.per_ticker_actions:
            act_df = pd.DataFrame(
                [
                    {
                        "Ticker": row["ticker"],
                        "Action": row["direction"],
                        "Gross ($)": fmt_currency(row["gross_dollars"], 2),
                        "Fee ($)": fmt_currency(row["tx_cost_usd"], 2),
                        "Shares Delta": f"{row['shares_delta']:+.4f}" if row["ticker"] != "CASH" else "—",
                    }
                    for row in imp.per_ticker_actions
                ]
            )
            st.dataframe(act_df, use_container_width=True, hide_index=True)

    sens_bundle = st.session_state.get("last_withdrawal_sens")
    if sens_bundle and sens_bundle.get("rows"):
        st.subheader("Withdrawal Sensitivity Comparison ($50,000 to $500,000)")
        if sens_bundle.get("requested_method") == "SELECTED":
            st.caption("Showing proportional liquidation sensitivity baseline across standard withdrawal tiers.")
        rows = sens_bundle["rows"]
        df_s = pd.DataFrame(
            [
                {
                    "Withdrawal": fmt_currency(r["withdrawal_usd"], 0),
                    "Status": r["status"],
                    "Post Value": fmt_currency(r["post_total_value_usd"], 0) if r["post_total_value_usd"] is not None else "UNAVAILABLE",
                    "Post Cash": fmt_currency(r["post_cash_usd"], 0) if r["post_cash_usd"] is not None else "—",
                    "Tx Cost": fmt_currency(r["tx_cost_usd"], 2) if r["tx_cost_usd"] is not None else "—",
                    "Exp Return": fmt_pct(r["expected_net_return_pct"]) if r["expected_net_return_pct"] is not None else "—",
                    "Exp Gain ($/yr)": fmt_currency(r["expected_dollar_gain_usd"], 0) if r["expected_dollar_gain_usd"] is not None else "—",
                    "Volatility": fmt_pct(r["annual_volatility_pct"]) if r["annual_volatility_pct"] is not None else "—",
                    "VaR 95% ($)": fmt_currency(r["var_95_usd"], 0) if r["var_95_usd"] is not None else "—",
                    "Mandate": r["mandate_status"],
                }
                for r in rows
            ]
        )
        st.dataframe(df_s, use_container_width=True, hide_index=True)
        st.plotly_chart(chart_withdrawal_sensitivity(rows), use_container_width=True)

    with st.expander("Post-Transaction Mandate Compliance & Policy Check", expanded=False):
        render_mandate_table(imp.post_mandate)

    ai_res = st.session_state.get("ai_results", {}).get("cashflow_explanation")
    if ai_res:
        with st.container(border=True):
            render_ai_status_header(ai_res, is_stale=(ai_res.get("portfolio_signature") != get_active_signature()))
            parsed = ai_res["envelope"].parsed_json if ai_res.get("envelope") else None
            if parsed:
                render_safe_md(f"**AI Cash-Flow Interpretation:** {parsed.get('direct_answer', '')}")
                render_safe_md(f"**Plain-English Summary:** {parsed.get('beginner_explanation', '')}")
            else:
                st.warning(f"AI explanation unavailable ({ai_res['validation'].status}): {ai_res['validation'].errors}")
                if st.button("Retry AI Explanation", key=f"{key_prefix}_retry_ai"):
                    st.session_state["ai_in_flight"] = True
                    try:
                        sens_payload = (st.session_state.get("last_withdrawal_sens") or {}).get("rows")
                        st.session_state["ai_results"]["cashflow_explanation"] = explain_cash_flow_impact(
                            portfolio, imp, sensitivity_rows=sens_payload
                        )
                    finally:
                        st.session_state["ai_in_flight"] = False
                    st.rerun()

    # Optional explicit confirmation to apply simulation to active portfolio
    with st.expander("Apply Simulation to Active Portfolio (Requires Explicit Confirmation)", expanded=False):
        st.warning("Applying a simulated cash flow permanently updates your session's active portfolio and invalidates prior AI briefings.")
        confirm_apply = st.checkbox("I explicitly confirm applying this simulated cash flow to my active portfolio.", key=f"{key_prefix}_confirm_apply")
        if st.button("Apply Simulated Cash Flow", key=f"{key_prefix}_apply_btn", disabled=not confirm_apply):
            set_active_portfolio(imp.post_portfolio)
            st.success("Applied simulated cash flow to the active portfolio.")
            st.rerun()
