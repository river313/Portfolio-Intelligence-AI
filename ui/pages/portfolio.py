"""
ui/pages/portfolio.py — Institutional Brokerage-Style Portfolio Dashboard & Editor

Displays prominent total portfolio value, expected return, dollar gain, volatility,
available cash, allocation donut chart, capital vs. risk contribution chart, readable
holdings table, visible mandate compliance status, active before/after simulation
comparison, Beginner vs. Professional explanation mode (reusing validated AI output),
and deterministic portfolio construction/editing without silent weight normalization.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.client import get_ai_config
from ai.portfolio_analyst import generate_portfolio_analysis
from core.mandate_engine import evaluate_mandate, get_mandate_presets
from core.models import MandateConstraints
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_target_weights,
    compute_portfolio_historical_series,
)
from core.universe import COMMON_AS_OF_DATE, UNIVERSE
from ui.charts import (
    chart_historical_performance,
    chart_portfolio_allocation,
    chart_weight_vs_risk_contribution,
)
from ui.components import (
    render_ai_status_header,
    render_eyebrow_header,
    render_kpi_row,
    render_mandate_table,
    render_manual_protocol_fallback,
    render_safe_md,
)
from ui.formatting import fmt_currency, fmt_pct, fmt_pp, fmt_shares
from ui.state import build_default_demo_portfolio, get_active_signature, set_active_portfolio


def _ensure_draft_from_active(portfolio, analytics) -> None:
    sig = get_active_signature()
    if st.session_state.get("pf_draft_source_sig") != sig or "pf_draft_rows" not in st.session_state:
        st.session_state["pf_draft_rows"] = [
            {
                "Ticker": pos["ticker"],
                "Investment Name": UNIVERSE[pos["ticker"]].name,
                "Allocation (%)": round(float(pos["weight_pct"]), 2),
            }
            for pos in analytics["positions"]
        ]
        st.session_state["pf_draft_capital"] = round(float(analytics["total_value"]), 2)
        st.session_state["pf_draft_name"] = str(portfolio.name)
        st.session_state["pf_draft_source_sig"] = sig


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    mandate = evaluate_mandate(portfolio, analytics)
    _ensure_draft_from_active(portfolio, analytics)

    fwd = analytics["modeled_forward"]
    hist = analytics.get("historical_trailing") or {}
    res_rule = next((r for r in mandate.get("rules", []) if r.get("rule_id") == "M4_RESERVE_FLOOR"), {})
    res_str = str(res_rule.get("actual") or f"{analytics['cash_weight_pct']:.1f}%")

    render_eyebrow_header(
        "Portfolio Overview",
        fmt_currency(analytics["total_value"], 2),
        f"{portfolio.name} ({portfolio.portfolio_id}) • Point-in-time valuation as of {portfolio.as_of_date}",
        badges=[
            (
                f"Policy: {mandate['overall_verdict']}",
                "pass" if mandate["mandatory_compliant"] else "fail",
            ),
            (f"{len(analytics['positions'])} Holdings + Cash", "info"),
        ],
    )

    # --- 4 Brokerage KPI Cards ---
    render_kpi_row(
        [
            {
                "label": "Expected Annual Return",
                "value": fmt_pct(fwd["net_expected_return_pct"]),
                "sub": "Forward CAPM net return (not guaranteed)",
                "tone": "pass",
            },
            {
                "label": "Expected Annual Gain",
                "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0),
                "sub": f"Gross return {fwd['gross_expected_return_pct']:.2f}% minus fees",
                "tone": "pass",
            },
            {
                "label": "Annualized Risk (Volatility)",
                "value": fmt_pct(fwd["annualized_volatility_pct"]),
                "sub": f"Sharpe: {fwd['forward_sharpe_ratio']:.3f} | 95% VaR: {analytics['parametric_downside_risk']['one_year_95_var_pct']:.2f}%",
                "tone": "info",
            },
            {
                "label": "Available Cash",
                "value": fmt_currency(analytics["cash_balance"], 0),
                "sub": f"{analytics['cash_weight_pct']:.1f}% cash | Reserve sleeve {res_str}",
                "tone": "muted",
            },
        ]
    )

    if hist.get("available"):
        st.caption(
            f"Verified Historical Performance ({hist.get('window_months', 60)}-mo): "
            f"Historical CAGR = {hist['cagr_pct']:.2f}% | Max Drawdown = {hist['max_drawdown_pct']:.2f}% "
            "(Historical returns differ mathematically from forward CAPM expectations.)"
        )

    # --- Visible Investment Restriction Status Banner ---
    if mandate["mandatory_compliant"]:
        st.success(f"Mandate Compliance: {mandate['overall_verdict']} — All mandatory risk & liquidity restrictions pass.")
    else:
        breach_txt = " | ".join(mandate.get("mandatory_failures", []))
        st.error(f"Investment Restriction Alert ({mandate['overall_verdict']}): {breach_txt}")

    # --- Active Simulation Before/After Comparison Banner (if a simulation ran without mutating active portfolio) ---
    active_cf = st.session_state.get("last_cashflow_impact")
    active_tr = st.session_state.get("last_trade_impact")
    if active_cf is not None or active_tr is not None:
        with st.container(border=True):
            st.markdown('<div class="pi-section-label">Active Hypothetical Simulation Preview (Active Portfolio Unchanged)</div>', unsafe_allow_html=True)
            if active_cf is not None:
                cf_pre = active_cf.pre_analytics
                cf_post = active_cf.post_analytics
                render_kpi_row(
                    [
                        {"label": f"Before ({active_cf.flow_type})", "value": fmt_currency(cf_pre["total_value"], 0), "sub": f"Cash {fmt_currency(cf_pre['cash_balance'], 0)}", "tone": "muted"},
                        {"label": f"After ({active_cf.funding_method})", "value": fmt_currency(cf_post["total_value"], 0), "sub": f"Cash {fmt_currency(cf_post['cash_balance'], 0)} | Fee {fmt_currency(active_cf.transaction_cost_usd, 2)}", "tone": "info"},
                        {"label": "Expected Return & Gain", "value": f"{cf_post['modeled_forward']['net_expected_return_pct']:.2f}%", "sub": f"{fmt_currency(cf_post['modeled_forward']['expected_annual_dollar_gain'], 0)}/yr ({fmt_pp(active_cf.deltas['expected_return_pp'])})", "tone": "pass"},
                        {"label": "Post-Sim Volatility", "value": f"{cf_post['modeled_forward']['annualized_volatility_pct']:.2f}%", "sub": f"Mandate: {active_cf.post_mandate['overall_verdict']}", "tone": "warn" if not active_cf.post_mandate["mandatory_compliant"] else "pass"},
                    ]
                )
            elif active_tr is not None:
                tr_pre = active_tr.pre_analytics
                tr_post = active_tr.post_analytics
                render_kpi_row(
                    [
                        {"label": f"Before ({active_tr.action} {active_tr.ticker})", "value": fmt_currency(tr_pre["total_value"], 0), "sub": f"Cash {fmt_currency(tr_pre['cash_balance'], 0)}", "tone": "muted"},
                        {"label": "After Trade Sim", "value": fmt_currency(tr_post["total_value"], 0), "sub": f"Fee {fmt_currency(active_tr.transaction_cost_usd, 2)} | Cash {fmt_currency(tr_post['cash_balance'], 0)}", "tone": "info"},
                        {"label": "Expected Return", "value": f"{tr_post['modeled_forward']['net_expected_return_pct']:.2f}%", "sub": f"Delta {fmt_pp(active_tr.deltas['net_expected_return_pp'])}", "tone": "pass"},
                        {"label": "Post-Trade Policy", "value": active_tr.post_mandate["overall_verdict"], "sub": f"Vol {tr_post['modeled_forward']['annualized_volatility_pct']:.2f}%", "tone": "warn" if not active_tr.post_mandate["mandatory_compliant"] else "pass"},
                    ]
                )

    # --- Allocation Donut + Weight vs. Risk Contribution ---
    ch1, ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
    with ch2:
        st.plotly_chart(chart_weight_vs_risk_contribution(analytics), use_container_width=True)

    # Plain-English concentration callout
    top_risk = max(analytics["risk_contributions_pct"].items(), key=lambda kv: kv[1], default=None)
    if top_risk:
        rk_tk, rk_pct = top_risk
        rk_w = analytics["weights"].get(rk_tk, 0.0) * 100.0
        st.caption(
            f"Plain-English Risk Insight: {rk_tk} represents {rk_w:.1f}% of your invested dollars but drives "
            f"{rk_pct:.2f}% of modeled portfolio variance because of higher volatility and beta exposure."
        )

    # --- Clean Readable Holdings Table ---
    st.markdown('<div class="pi-section-label">Portfolio Holdings & Cash</div>', unsafe_allow_html=True)
    pos_rows = [
        {
            "Ticker": pos["ticker"],
            "Company / Fund": UNIVERSE[pos["ticker"]].name,
            "Asset Class": pos["asset_class"].replace("_", " ").title(),
            "Shares": fmt_shares(pos["quantity"], 2),
            "Price": fmt_currency(pos["unadj_price"], 2),
            "Position Value": fmt_currency(pos["market_value"], 2),
            "Weight": fmt_pct(pos["weight_pct"]),
            "Risk Share": fmt_pct(analytics["risk_contributions_pct"].get(pos["ticker"], 0.0)),
        }
        for pos in analytics["positions"]
    ]
    pos_rows.append(
        {
            "Ticker": "CASH",
            "Company / Fund": "Cash & Equivalents",
            "Asset Class": "Cash",
            "Shares": "—",
            "Price": "$1.00",
            "Position Value": fmt_currency(analytics["cash_balance"], 2),
            "Weight": fmt_pct(analytics["cash_weight_pct"]),
            "Risk Share": "0.00%",
        }
    )
    st.dataframe(pd.DataFrame(pos_rows), use_container_width=True, hide_index=True)

    with st.expander("Historical 60-Month Performance & Full Mandate Policy Table", expanded=False):
        series = compute_portfolio_historical_series(portfolio)
        st.plotly_chart(chart_historical_performance(series), use_container_width=True)
        render_mandate_table(mandate)
        st.caption(
            "Pooled ETFs (SPY, QQQ, ACWI, LQD) report zero direct single-issuer weight because constituent look-through data is unavailable."
        )

    # --- Beginner vs Professional Explanation Mode (Reusing Existing Validated AI) ---
    with st.container(border=True):
        ex_l, ex_r = st.columns([2.2, 1.0])
        with ex_l:
            mode = st.radio(
                "Explanation Perspective",
                options=["Plain-English Mode", "Professional Institutional Mode"],
                horizontal=True,
                key="pf_explain_mode",
            )
        with ex_r:
            st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
            gen_pf_ai = st.button(
                "Explain Active Portfolio (AI)",
                key="pf_gen_ai_btn",
                use_container_width=True,
                disabled=bool(st.session_state.get("ai_in_flight", False)) or not get_ai_config()["api_key_configured"],
            )
        if gen_pf_ai:
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Generating validated AI explanation..."):
                    st.session_state["ai_results"]["portfolio_analysis"] = generate_portfolio_analysis(portfolio)
            finally:
                st.session_state["ai_in_flight"] = False

        pa = st.session_state.get("ai_results", {}).get("portfolio_analysis")
        if pa:
            render_ai_status_header(pa, is_stale=(pa.get("portfolio_signature") != get_active_signature()))
            parsed = pa["envelope"].parsed_json if pa.get("envelope") else None
            if parsed:
                if mode == "Plain-English Mode":
                    render_safe_md(parsed.get("beginner_summary", ""))
                else:
                    render_safe_md(parsed.get("professional_analysis", ""))
                    if parsed.get("mandate_assessment"):
                        render_safe_md(f"**Mandate & Restrictions:** {parsed['mandate_assessment']}")
            else:
                render_manual_protocol_fallback(pa, "pf_ai_fb")
        else:
            st.caption(
                "Click 'Explain Active Portfolio (AI)' or run a guided review in AI Workspace to view validated Plain-English or Professional commentary."
            )

    # --- Portfolio Editor & Rebalance Controls ---
    with st.expander("Customize Portfolio Holdings, Capital & Advanced Settings", expanded=False):
        top_c1, top_c2, top_c3 = st.columns([1.8, 1.2, 0.9])
        with top_c1:
            pf_name = st.text_input("Portfolio Name", value=st.session_state.get("pf_draft_name", portfolio.name), key="pf_name_input")
            st.session_state["pf_draft_name"] = pf_name
        with top_c2:
            draft_capital = st.number_input(
                "Total Starting Capital ($)",
                min_value=10_000.0,
                max_value=100_000_000.0,
                value=float(st.session_state.get("pf_draft_capital", analytics["total_value"])),
                step=25_000.0,
                key="pf_cap_input",
            )
            st.session_state["pf_draft_capital"] = float(draft_capital)
        with top_c3:
            st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
            if st.button("Reset to Demo Portfolio", key="pf_reset_btn", use_container_width=True):
                demo = build_default_demo_portfolio()
                set_active_portfolio(demo)
                st.session_state.pop("pf_draft_source_sig", None)
                st.rerun()

        draft_rows = list(st.session_state.get("pf_draft_rows", []))
        df_edit = pd.DataFrame(draft_rows) if draft_rows else pd.DataFrame(columns=["Ticker", "Investment Name", "Allocation (%)"])
        edited_df = st.data_editor(
            df_edit,
            key="pf_holdings_editor",
            use_container_width=True,
            hide_index=True,
            num_rows="fixed",
            disabled=["Ticker", "Investment Name"],
            column_config={
                "Allocation (%)": st.column_config.NumberColumn("Allocation (%)", min_value=0.0, max_value=100.0, step=0.5, format="%.2f"),
            },
        )
        draft_rows = edited_df.to_dict(orient="records")
        st.session_state["pf_draft_rows"] = draft_rows

        alloc_pct = sum(float(r.get("Allocation (%)", 0.0) or 0.0) for r in draft_rows)
        rem_pct = 100.0 - alloc_pct
        held_set = {r["Ticker"] for r in draft_rows}
        available_to_add = [t for t in UNIVERSE.keys() if t not in held_set]

        add_c1, add_c2, add_c3 = st.columns([2.0, 1.0, 0.9])
        with add_c1:
            add_tkr = st.selectbox(
                "Add Supported Security",
                options=available_to_add if available_to_add else ["All supported securities included"],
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

        if rem_pct < -0.05:
            st.error(f"Total investment allocation is {alloc_pct:.2f}% (exceeds 100.00% by {abs(rem_pct):.2f}%). Reduce allocations or remove a holding before applying.")
        else:
            st.success(f"Valid allocation: {alloc_pct:.2f}% invested + {max(0.0, rem_pct):.2f}% in Cash = 100.00% total.")

        presets = get_mandate_presets()
        preset_names = list(presets.keys())
        cur_preset = portfolio.constraints.preset_name if portfolio.constraints.preset_name in presets else preset_names[0]

        with st.expander("Advanced Portfolio Settings (Mandate Rules, Fees & Benchmark)", expanded=False):
            selected_preset = st.selectbox("Mandate Preset", options=preset_names, index=preset_names.index(cur_preset), key="pf_preset_sel")
            base_c = presets[selected_preset] if selected_preset != portfolio.constraints.preset_name else portfolio.constraints
            bm = st.selectbox("Benchmark Ticker", options=["SPY", "QQQ", "ACWI"], index=["SPY", "QQQ", "ACWI"].index(base_c.benchmark_ticker) if base_c.benchmark_ticker in {"SPY", "QQQ", "ACWI"} else 0, key="pf_bm")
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
