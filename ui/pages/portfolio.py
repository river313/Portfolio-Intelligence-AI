"""
ui/pages/portfolio.py — Simplified Portfolio Builder & Expandable Mandate Settings
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.mandate_engine import evaluate_mandate, get_mandate_presets
from core.market_data import get_actual_unadjusted_prices
from core.models import MandateConstraints
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_target_weights,
)
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, UNIVERSE
from ui.components import (
    render_eyebrow_header,
    render_kpi_row,
    render_mandate_table,
)
from ui.formatting import fmt_currency, fmt_pct
from ui.state import build_default_demo_portfolio, set_active_portfolio


def _ensure_draft_from_active(portfolio) -> None:
    """Keep an editable holdings draft in session state synchronized when portfolio switches."""
    sig = f"{portfolio.portfolio_id}:{len(portfolio.holdings)}:{round(portfolio.total_value, 2)}:{round(portfolio.cash_balance, 2)}"
    if st.session_state.get("pf_draft_source_sig") != sig or "pf_draft_rows" not in st.session_state:
        prices = get_actual_unadjusted_prices()
        tot = portfolio.total_value
        rows = []
        for h in portfolio.holdings:
            if h.quantity <= 0:
                continue
            amt = h.quantity * prices.get(h.ticker, h.market_price)
            pct = (amt / tot * 100.0) if tot > 0 else 0.0
            rows.append(
                {
                    "Ticker": h.ticker,
                    "Investment Name": UNIVERSE[h.ticker].name,
                    "Allocation (%)": round(pct, 2),
                }
            )
        st.session_state["pf_draft_rows"] = rows
        st.session_state["pf_draft_capital"] = float(round(tot, 2))
        st.session_state["pf_draft_source_sig"] = sig


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    mandate = evaluate_mandate(portfolio, analytics)
    _ensure_draft_from_active(portfolio)

    render_eyebrow_header(
        "Portfolio Management",
        "My Portfolio",
        "Manage investments cleanly, monitor allocated vs. unallocated cash, and inspect policy constraints.",
        badges=[(f"ID: {portfolio.portfolio_id}", "info")],
    )

    draft_rows = st.session_state.get("pf_draft_rows", [])
    draft_capital = float(st.session_state.get("pf_draft_capital", analytics["total_value"]))
    alloc_pct = sum(float(r.get("Allocation (%)", 0.0) or 0.0) for r in draft_rows)
    alloc_usd = draft_capital * (alloc_pct / 100.0)
    rem_pct = 100.0 - alloc_pct
    rem_usd = draft_capital - alloc_usd

    render_kpi_row(
        [
            {"label": "Total Capital", "value": fmt_currency(draft_capital, 0), "sub": f"Active Saved: {fmt_currency(analytics['total_value'], 0)}", "tone": "muted"},
            {"label": "Allocated Investments", "value": fmt_currency(alloc_usd, 0), "sub": f"{alloc_pct:.2f}% across {len(draft_rows)} holding(s)", "tone": "info"},
            {
                "label": "Remaining / Unallocated Cash",
                "value": fmt_currency(rem_usd, 0),
                "sub": f"{rem_pct:.2f}% cash reserve",
                "tone": "pass" if rem_pct >= -1e-4 else "fail",
            },
            {
                "label": "Mandate Posture",
                "value": "COMPLIANT" if mandate["mandatory_compliant"] else "BREACH",
                "sub": f"Equity: {fmt_pct(analytics['equity_weight_pct'])} | Max Issuer: {fmt_pct(analytics['max_direct_issuer_pct'])}",
                "tone": "pass" if mandate["mandatory_compliant"] else "fail",
            },
        ]
    )

    top_a, top_b = st.columns([2.2, 1.0])
    with top_a:
        pf_name = st.text_input("Portfolio Name", value=portfolio.name, key="pf_name_input")
    with top_b:
        if st.button("Load Baseline Portfolio ($1M)", key="pf_reset_baseline", use_container_width=True):
            set_active_portfolio(build_default_demo_portfolio())
            st.session_state.pop("pf_draft_source_sig", None)
            st.success("Restored Baseline Institutional Portfolio.")
            st.rerun()

    st.session_state.setdefault("pf_draft_capital", float(draft_capital))
    st.number_input(
        "Total Portfolio Capital ($)",
        min_value=1_000.0,
        max_value=500_000_000.0,
        step=10_000.0,
        key="pf_draft_capital",
    )

    # --- Editable Holdings Table + Add/Remove Controls ---
    st.subheader("Portfolio Holdings")
    st.caption("Edit Allocation (%) directly below or add/remove supported securities. Unallocated capital stays in Cash automatically unless over 100%.")

    draft_df = pd.DataFrame(draft_rows) if draft_rows else pd.DataFrame(columns=["Ticker", "Investment Name", "Allocation (%)"])
    for row in draft_rows:
        row["Investment Amount ($)"] = round(draft_capital * (float(row["Allocation (%)"]) / 100.0), 2)
    if draft_rows:
        draft_df = pd.DataFrame(draft_rows)[["Ticker", "Investment Name", "Allocation (%)", "Investment Amount ($)"]]
    else:
        draft_df = pd.DataFrame(columns=["Ticker", "Investment Name", "Allocation (%)", "Investment Amount ($)"])

    edited_df = st.data_editor(
        draft_df,
        use_container_width=True,
        hide_index=True,
        disabled=["Ticker", "Investment Name", "Investment Amount ($)"],
        column_config={
            "Allocation (%)": st.column_config.NumberColumn("Allocation (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.2f"),
            "Investment Amount ($)": st.column_config.NumberColumn("Investment Amount ($)", format="$%,.2f"),
        },
        key="pf_holdings_editor",
    )

    # Sync edited weights back cleanly
    if isinstance(edited_df, pd.DataFrame) and not edited_df.empty:
        new_rows = []
        for _, r in edited_df.iterrows():
            new_rows.append(
                {
                    "Ticker": str(r["Ticker"]),
                    "Investment Name": str(r["Investment Name"]),
                    "Allocation (%)": float(r["Allocation (%)"] or 0.0),
                }
            )
        st.session_state["pf_draft_rows"] = new_rows
        draft_rows = new_rows

    # Recompute live validation after possible edits
    alloc_pct = sum(float(r.get("Allocation (%)", 0.0) or 0.0) for r in draft_rows)
    rem_pct = 100.0 - alloc_pct

    add_c1, add_c2, add_c3 = st.columns([1.4, 1.0, 0.9])
    existing_t = {r["Ticker"] for r in draft_rows}
    available_to_add = [t for t in ALL_MARKET_TICKERS if t not in existing_t]
    with add_c1:
        add_tkr = st.selectbox(
            "Add Supported Security",
            options=available_to_add or ["All supported securities held"],
            format_func=lambda t: f"{t} — {UNIVERSE[t].name}" if t in UNIVERSE else t,
            key="pf_add_tkr",
            disabled=not available_to_add,
        )
    with add_c2:
        add_pct = st.number_input("New Allocation (%)", 0.0, 100.0, min(5.0, max(0.0, rem_pct)), 1.0, key="pf_add_pct", disabled=not available_to_add)
    with add_c3:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Add Position", key="pf_add_btn", use_container_width=True, disabled=not available_to_add):
            draft_rows.append(
                {
                    "Ticker": add_tkr,
                    "Investment Name": UNIVERSE[add_tkr].name,
                    "Allocation (%)": float(add_pct),
                }
            )
            st.session_state["pf_draft_rows"] = draft_rows
            st.rerun()

    if draft_rows:
        rem_c1, rem_c2 = st.columns([2.4, 0.9])
        with rem_c1:
            rm_tkr = st.selectbox(
                "Remove Holding",
                options=[r["Ticker"] for r in draft_rows],
                format_func=lambda t: f"{t} — {UNIVERSE[t].name}",
                key="pf_rm_tkr",
            )
        with rem_c2:
            st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
            if st.button("Remove Selected", key="pf_rm_btn", use_container_width=True):
                st.session_state["pf_draft_rows"] = [r for r in draft_rows if r["Ticker"] != rm_tkr]
                st.rerun()

    # Clear explicit validation feedback (never silently normalize!)
    if rem_pct < -0.05:
        st.error(f"Total investment allocation is {alloc_pct:.2f}% (exceeds 100.00% by {abs(rem_pct):.2f}%). Reduce allocations or remove a holding before applying.")
    else:
        st.success(f"Valid allocation: {alloc_pct:.2f}% invested + {max(0.0, rem_pct):.2f}% in Cash = 100.00% total.")

    # --- Expandable Advanced Portfolio Settings ---
    presets = get_mandate_presets()
    preset_names = list(presets.keys())
    cur_preset = portfolio.constraints.preset_name if portfolio.constraints.preset_name in presets else preset_names[0]

    with st.expander("Advanced Portfolio Settings (Mandate Rules, Fees & Benchmark)", expanded=False):
        selected_preset = st.selectbox(
            "Mandate Preset",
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
            max_vol = st.number_input("Max Volatility Ceiling (%, 0 = Uncapped)", 0.0, 60.0, float(base_c.max_volatility_pct or 0.0), 0.5, key="pf_max_vol")
            downside_alert = st.number_input("Scenario Loss Alert (%)", 1.0, 60.0, float(base_c.downside_alert_pct), 0.5, key="pf_down_alert")

        f1, f2 = st.columns(2)
        with f1:
            adv_bps = st.number_input("Advisory Fee (bps)", 0.0, 200.0, float(base_c.advisory_fee_bps), 2.5, key="pf_adv_bps")
        with f2:
            tx_bps = st.number_input("Transaction Cost (bps)", 0.0, 200.0, float(base_c.transaction_cost_bps), 2.5, key="pf_tx_bps")

    if st.button("Apply Portfolio Configuration", type="primary", key="pf_apply_btn", disabled=(rem_pct < -0.05)):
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
        target_weights = {r["Ticker"]: float(r["Allocation (%)"]) / 100.0 for r in draft_rows if float(r["Allocation (%)"]) > 0}
        if rem_pct > 1e-4:
            target_weights["CASH"] = max(0.0, rem_pct) / 100.0

        try:
            new_p = build_portfolio_from_target_weights(
                portfolio_id=portfolio.portfolio_id,
                name=pf_name.strip() or "Custom Portfolio",
                total_capital_usd=draft_capital,
                target_weights=target_weights,
                constraints=constraints,
                as_of_date=COMMON_AS_OF_DATE,
            )
            set_active_portfolio(new_p)
            st.session_state.pop("pf_draft_source_sig", None)
            st.success("Active portfolio updated cleanly. Previous AI insights now show STALE indicators.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not build portfolio: {exc}")

    st.divider()
    st.subheader("Active Policy & Mandate Compliance")
    render_mandate_table(mandate)
    st.caption(
        "Pooled ETFs (SPY, QQQ, ACWI, LQD) report zero direct single-issuer weight because constituent look-through data is unavailable."
    )
