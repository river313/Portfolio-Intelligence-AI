"""
ui/pages/portfolio.py — My Portfolio & Mandate Configuration Workspace
"""

from __future__ import annotations

import streamlit as st

from core.mandate_engine import evaluate_mandate, get_mandate_presets
from core.models import MandateConstraints
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_quantities,
    build_portfolio_from_target_weights,
)
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, UNIVERSE
from ui.components import render_kpi_row, render_mandate_table, render_page_header
from ui.formatting import fmt_currency, fmt_pct
from ui.state import DEFAULT_DEMO_WEIGHTS, build_default_demo_portfolio, set_active_portfolio


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    mandate = evaluate_mandate(portfolio, analytics)

    render_page_header(
        "My Portfolio & Mandate",
        "Build or customize any portfolio using target weights or exact share quantities, and configure institutional constraints.",
        badges=[(f"Active ID: {portfolio.portfolio_id}", "info")],
    )

    render_kpi_row(
        [
            {"label": "Total Capital", "value": fmt_currency(analytics["total_value"], 0), "tone": "info"},
            {"label": "Invested Securities", "value": fmt_currency(analytics["invested_value"], 0), "tone": "muted"},
            {"label": "Cash Reserve", "value": fmt_currency(analytics["cash_balance"], 0), "sub": fmt_pct(analytics["cash_weight_pct"]), "tone": "pass"},
            {
                "label": "Active Equity Exposure",
                "value": fmt_pct(analytics["equity_weight_pct"]),
                "sub": f"Limit: <= {portfolio.constraints.max_equity_pct:.1f}%",
                "tone": "pass" if analytics["equity_weight_pct"] <= portfolio.constraints.max_equity_pct + 1e-4 else "fail",
            },
        ]
    )

    presets = get_mandate_presets()
    preset_names = list(presets.keys())
    cur_preset = portfolio.constraints.preset_name if portfolio.constraints.preset_name in presets else preset_names[0]

    col_left, col_right = st.columns([1.05, 1.0])

    with col_left:
        st.subheader("1. Portfolio Allocation Builder")
        if st.button("Reset to Balanced Institutional Baseline ($1,000,000)", key="pf_reset_baseline"):
            set_active_portfolio(build_default_demo_portfolio())
            st.success("Baseline Balanced Institutional Portfolio restored.")
            st.rerun()

        pf_name = st.text_input("Portfolio Name", value=portfolio.name, key="pf_name_input")
        pf_id = st.text_input("Portfolio Identifier", value=portfolio.portfolio_id, key="pf_id_input")
        builder_mode = st.radio(
            "Construction Mode",
            ["Target Weights (% of Capital)", "Exact Share Quantities + Cash"],
            horizontal=True,
            key="pf_builder_mode",
        )

        cur_weights = analytics["weights"]
        if builder_mode.startswith("Target Weights"):
            total_cap = st.number_input(
                "Total Portfolio Capital ($)",
                min_value=1000.0,
                max_value=500_000_000.0,
                value=float(round(analytics["total_value"], 2)),
                step=10_000.0,
                key="pf_total_cap",
            )
            st.caption("Specify percentage allocations across supported assets and cash (auto-normalizable or exact 100%).")
            input_pcts = {}
            cols = st.columns(3)
            all_keys = ALL_MARKET_TICKERS + ["CASH"]
            for idx, t in enumerate(all_keys):
                default_val = float(round(cur_weights.get(t, DEFAULT_DEMO_WEIGHTS.get(t, 0.0)) * 100.0, 2))
                with cols[idx % 3]:
                    input_pcts[t] = st.number_input(
                        f"{t} (%)",
                        min_value=0.0,
                        max_value=100.0,
                        value=default_val,
                        step=1.0,
                        key=f"pf_w_{t}",
                    )
            sum_pct = sum(input_pcts.values())
            if abs(sum_pct - 100.0) <= 0.05:
                st.success(f"Target Allocation Total: {sum_pct:.2f}% (Valid)")
            else:
                st.warning(f"Target Allocation Total: {sum_pct:.2f}% (Must equal 100.00% or use Normalize)")
            auto_norm = st.checkbox("Normalize weights proportionally to 100% on apply", value=False, key="pf_auto_norm")
        else:
            cash_qty = st.number_input(
                "Cash Balance ($)",
                min_value=0.0,
                max_value=500_000_000.0,
                value=float(round(analytics["cash_balance"], 2)),
                step=5000.0,
                key="pf_cash_qty",
            )
            cur_qty_map = {h.ticker: h.quantity for h in portfolio.holdings}
            input_qtys = {}
            cols = st.columns(3)
            for idx, t in enumerate(ALL_MARKET_TICKERS):
                with cols[idx % 3]:
                    input_qtys[t] = st.number_input(
                        f"{t} Shares",
                        min_value=0.0,
                        max_value=10_000_000.0,
                        value=float(round(cur_qty_map.get(t, 0.0), 4)),
                        step=10.0,
                        key=f"pf_q_{t}",
                    )

    with col_right:
        st.subheader("2. Mandate & Policy Constraints")
        selected_preset = st.selectbox(
            "Load Mandate Preset",
            options=preset_names,
            index=preset_names.index(cur_preset),
            key="pf_preset_sel",
        )
        base_c = presets[selected_preset] if selected_preset != portfolio.constraints.preset_name else portfolio.constraints

        bm = st.selectbox(
            "Benchmark Ticker",
            options=["SPY", "QQQ", "ACWI"],
            index=["SPY", "QQQ", "ACWI"].index(base_c.benchmark_ticker) if base_c.benchmark_ticker in {"SPY", "QQQ", "ACWI"} else 0,
            key="pf_bm",
        )
        m1, m2 = st.columns(2)
        with m1:
            target_ret = st.number_input("Target Net Return (%)", 0.0, 25.0, float(base_c.target_net_return_pct or 6.5), 0.25, key="pf_tgt_ret")
            min_cash = st.number_input("Min Cash Floor (%)", 0.0, 50.0, float(base_c.min_cash_pct), 0.5, key="pf_min_cash")
            min_res = st.number_input("Min Reserve Sleeve (%)", 0.0, 80.0, float(base_c.min_reserve_pct), 1.0, key="pf_min_res")
            min_liq = st.number_input("Min 5-Day Liquidity (%)", 0.0, 100.0, float(base_c.min_liquidity_pct), 1.0, key="pf_min_liq")
        with m2:
            max_iss = st.number_input("Max Direct Single Issuer (%)", 1.0, 100.0, float(base_c.max_single_issuer_pct), 0.5, key="pf_max_iss")
            max_eq = st.number_input("Max Equity Allocation (%)", 0.0, 100.0, float(base_c.max_equity_pct), 1.0, key="pf_max_eq")
            max_vol = st.number_input(
                "Max Volatility Ceiling (%, 0 = Uncapped)",
                0.0,
                60.0,
                float(base_c.max_volatility_pct or 0.0),
                0.5,
                key="pf_max_vol",
            )
            downside_alert = st.number_input("Scenario Loss Alert (%)", 1.0, 60.0, float(base_c.downside_alert_pct), 0.5, key="pf_down_alert")

        f1, f2 = st.columns(2)
        with f1:
            adv_bps = st.number_input("Advisory Fee (bps)", 0.0, 200.0, float(base_c.advisory_fee_bps), 2.5, key="pf_adv_bps")
        with f2:
            tx_bps = st.number_input("Transaction Cost (bps)", 0.0, 200.0, float(base_c.transaction_cost_bps), 2.5, key="pf_tx_bps")

    if st.button("Apply Portfolio & Mandate Configuration", type="primary", key="pf_apply_btn"):
        constraints = MandateConstraints(
            preset_name=selected_preset,
            benchmark_ticker=bm,
            target_net_return_pct=target_ret,
            min_cash_pct=min_cash,
            min_reserve_pct=min_res,
            min_liquidity_pct=min_liq,
            max_single_issuer_pct=max_iss,
            max_equity_pct=max_eq,
            max_volatility_pct=None if max_vol <= 0 else max_vol,
            downside_alert_pct=downside_alert,
            advisory_fee_bps=adv_bps,
            transaction_cost_bps=tx_bps,
        )
        try:
            if builder_mode.startswith("Target Weights"):
                raw_sum = sum(input_pcts.values())
                if raw_sum <= 0:
                    st.error("Total allocation must be positive.")
                elif not auto_norm and abs(raw_sum - 100.0) > 0.1:
                    st.error(f"Target allocations sum to {raw_sum:.2f}%. Adjust to 100% or enable normalization.")
                else:
                    norm_weights = {t: v / raw_sum for t, v in input_pcts.items() if v > 0}
                    new_p = build_portfolio_from_target_weights(
                        portfolio_id=pf_id.strip() or "PI-CUSTOM",
                        name=pf_name.strip() or "Custom Portfolio",
                        total_capital_usd=float(total_cap),
                        target_weights=norm_weights,
                        constraints=constraints,
                        as_of_date=COMMON_AS_OF_DATE,
                    )
                    set_active_portfolio(new_p)
                    st.success("Active portfolio updated. Prior simulated trades/stress results cleared and prior AI briefs flagged stale.")
                    st.rerun()
            else:
                clean_qtys = {t: float(q) for t, q in input_qtys.items() if float(q) > 0}
                new_p = build_portfolio_from_quantities(
                    portfolio_id=pf_id.strip() or "PI-CUSTOM",
                    name=pf_name.strip() or "Custom Portfolio",
                    cash_balance=float(cash_qty),
                    quantities=clean_qtys,
                    constraints=constraints,
                    as_of_date=COMMON_AS_OF_DATE,
                )
                set_active_portfolio(new_p)
                st.success("Active portfolio updated from share quantities.")
                st.rerun()
        except Exception as exc:
            st.error(f"Portfolio validation error: {exc}")

    st.divider()
    st.subheader("Active Policy & Mandate Compliance Check")
    render_mandate_table(mandate)
    st.caption(
        "Universe Disclosure: Pooled ETFs (SPY, QQQ, ACWI, LQD) count as zero direct single-corporate-issuer weight unless underlying constituent data is provided."
    )
