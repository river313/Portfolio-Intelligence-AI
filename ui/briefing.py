"""
ui/briefing.py — Reusable Structured Visual Financial Briefing Components

Replaces wall-of-text AI dumps with a consistent, institutional, number-verified
9-section briefing layout:
  1. Executive Overview
  2. Executive Assessment (AI concise summary + Strengths vs. Weaknesses cards)
  3. Portfolio Performance and Allocation (Historical separated from Forward CAPM)
  4. Risk Analysis (Grouped Horizontal Weight vs. Risk Bar + Concentration Alerts)
  5. Investment Restriction Assessment (Structured Mandate Rows — Never fakes PASS)
  6. Corporate Valuation (Intrinsic DCF vs. Price, Gaps, Drivers & Refusal Notes)
  7. AI Action Considerations (Prioritized Table/Cards + Contextual Workflow Buttons)
  8. Detailed Institutional Analysis (Expandable Deep-Dive)
  9. Sources & Validation (Expandable Provenance, Raw JSON & Diagnostics)
"""

from __future__ import annotations

import html
import json
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from core.portfolio_engine import analyze_portfolio
from core.universe import UNIVERSE
from ui.analysis_flows import MANDATORY_CHECKS_DISCLOSURE
from ui.charts import (
    chart_asset_class_allocation,
    chart_historical_performance,
    chart_portfolio_allocation,
    chart_weight_vs_risk_contribution,
)
from ui.components import (
    render_ai_status_header,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_refusal_panel,
    render_safe_md,
)
from ui.formatting import (
    fmt_bps,
    fmt_currency,
    fmt_millions,
    fmt_pct,
    fmt_ratio,
)
from ui.state import is_guided_bundle_stale
from ui.theme import COLORS


def _derive_strengths_and_weaknesses(analytics: dict, mandate: dict, valuations: dict) -> tuple[list[str], list[str]]:
    """Derive deterministic strengths & weaknesses directly from verified engine outputs."""
    strengths: List[str] = []
    weaknesses: List[str] = []

    fwd = analytics["modeled_forward"]
    if analytics["cash_weight_pct"] >= 3.0:
        strengths.append(f"Liquidity buffer at {fmt_pct(analytics['cash_weight_pct'])} ({fmt_currency(analytics['cash_balance'], 0)}) in Cash.")
    if analytics["liquid_within_window_pct"] >= 90.0:
        strengths.append(f"{fmt_pct(analytics['liquid_within_window_pct'])} of capital settles within the 5-day liquidity window.")
    if (fwd.get("forward_sharpe_ratio") or 0.0) > 0:
        strengths.append(f"Positive modeled net expected return of {fmt_pct(fwd['net_expected_return_pct'])} (Sharpe {fmt_ratio(fwd['forward_sharpe_ratio'])}).")
    for r in mandate.get("rules", []):
        act_v = r.get("actual") if r.get("actual") is not None else "Unavailable"
        lim_v = r.get("limit") if r.get("limit") is not None else "N/A"
        if r.get("status") == "PASS" and r.get("category") == "MANDATORY":
            strengths.append(f"{r.get('name')}: {act_v} (meets {lim_v}).")
            if len(strengths) >= 4:
                break

    for r in mandate.get("rules", []):
        act_v = r.get("actual") if r.get("actual") is not None else "Unavailable"
        lim_v = r.get("limit") if r.get("limit") is not None else "N/A"
        if r.get("status") == "FAIL":
            weaknesses.append(f"{r.get('name')} breach: {act_v} vs. {lim_v} ({r.get('detail')}).")
        elif r.get("status") == "UNAVAILABLE":
            weaknesses.append(f"Unavailable evidence: {r.get('name')} ({act_v}) — {r.get('detail')}")

    rc = analytics.get("risk_contributions_pct", {})
    weights = analytics.get("weights", {})
    for tkr, r_pct in sorted(rc.items(), key=lambda x: x[1], reverse=True):
        w_pct = weights.get(tkr, 0.0) * 100.0
        if r_pct >= 15.0 and w_pct > 0 and (r_pct / w_pct) >= 2.0:
            weaknesses.append(f"Concentration skew: {tkr} is {w_pct:.2f}% of capital but drives {r_pct:.2f}% of portfolio risk.")

    for tk, vdata in valuations.items():
        vr = vdata.get("valuation")
        if vr and vr.dcf_supported and vr.dcf_upside_downside_pct is not None and vr.dcf_upside_downside_pct < 0:
            weaknesses.append(f"{tk} DCF valuation gap: intrinsic value ${vr.fcff_base_per_share:.2f} vs. market ${vr.market_price:.2f} ({vr.dcf_upside_downside_pct:+.2f}%).")

    if not strengths:
        strengths.append("Deterministic pricing, liquidity, and valuation checks completed cleanly.")
    if not weaknesses:
        weaknesses.append("No mandatory breaches or severe concentration skews detected on direct holdings.")
    return strengths[:5], weaknesses[:5]


def _build_prioritized_considerations(analytics: dict, mandate: dict, valuations: dict) -> List[Dict[str, Any]]:
    """
    Construct conditional, governance-compliant action considerations anchored strictly in
    engine outputs without recommending unapproved mandate relaxation or unsimulated trades.
    """
    items: List[Dict[str, Any]] = []
    weights = analytics.get("weights", {})
    issuer_to_ticker = {
        p.get("issuer"): p.get("ticker")
        for p in analytics.get("positions", [])
        if not p.get("exempt_from_issuer_limit", False)
    }

    # 1. Single-issuer concentration breaches (e.g., AAPL > 8%)
    m6 = next((r for r in mandate.get("rules", []) if r.get("rule_id") == "M6_DIRECT_ISSUER_CAP"), None)
    if m6 and m6.get("status") == "FAIL":
        for iss_name, exp_pct in sorted(analytics.get("direct_issuer_exposure_pct", {}).items(), key=lambda x: x[1], reverse=True):
            tk = issuer_to_ticker.get(iss_name, iss_name)
            if exp_pct > 0:
                items.append(
                    {
                        "title": f"Single-Issuer Concentration Breach ({tk})",
                        "finding": f"Direct {tk} position exceeds the active direct single-issuer limit (subject to human committee review).",
                        "evidence": f"Actual direct {iss_name} ({tk}) exposure is {m6.get('actual')} vs. required threshold {m6.get('limit')}.",
                        "consideration": (
                            f"Run a hypothetical trim simulation for {tk} in Decision Lab to verify whether a sized reduction restores "
                            f"compliance after accounting for transaction costs and the resulting change in total portfolio value "
                            f"(do not assume raw dollar excess equals the required trade size)."
                        ),
                        "tradeoff": "Trimming single-stock equity incurs transaction friction, alters cash/reserve weights, and may reduce modeled forward CAPM return.",
                        "reversal": "Simulate compliant post-trade weights in Decision Lab before acting; any change to the mandate ceiling itself requires separate explicit committee authorization.",
                        "action_label": f"Simulate Trimming {tk}",
                        "nav_target": "Decision Lab",
                        "workflow": "Simulate a trade",
                        "pre_ticker": tk,
                        "pre_action": "REDUCE",
                    }
                )
                break

    # 2. Disproportionate risk contributors (e.g., IREN 5% weight -> 32.42% risk)
    rc = analytics.get("risk_contributions_pct", {})
    for tk, r_pct in sorted(rc.items(), key=lambda x: x[1], reverse=True):
        w_pct = weights.get(tk, 0.0) * 100.0
        if r_pct >= 15.0 and w_pct > 0 and (r_pct / w_pct) >= 2.0:
            items.append(
                {
                    "title": f"High Risk Concentration in {tk}",
                    "finding": f"{tk} drives disproportionate variance relative to its portfolio capital share.",
                    "evidence": f"Capital weight of {w_pct:.2f}% accounts for {r_pct:.2f}% of modeled portfolio variance.",
                    "consideration": f"Conditionally evaluate corporate-to-portfolio stress sensitivity on {tk} or simulate risk-reducing allocation shifts in Decision Lab.",
                    "tradeoff": "Sizing down high-beta equity lowers volatility and 95% VaR but forfeits modeled forward CAPM expected return.",
                    "reversal": "Sustained reduction in realized volatility or verified improvement in contracted operating cash-flow stability.",
                    "action_label": f"Stress-Test {tk}",
                    "nav_target": "Decision Lab",
                    "workflow": "Stress-test my portfolio",
                    "pre_ticker": tk,
                }
            )
            break

    # 3. DCF valuation gap check (clearly distinguished from CAPM expected return)
    for tk, vdata in valuations.items():
        vr = vdata.get("valuation")
        if vr and vr.dcf_supported:
            items.append(
                {
                    "title": f"Intrinsic DCF Valuation Gap ({tk})",
                    "finding": f"Multi-year FCFF intrinsic value differs from current as-of market price ({vr.dcf_upside_downside_pct:+.2f}% valuation gap; distinct from 1-year CAPM expected return).",
                    "evidence": f"Base FCFF intrinsic value ${vr.fcff_base_per_share:.2f} vs. as-of market price ${vr.market_price:.2f}.",
                    "consideration": f"Inspect WACC, margin, CapEx sensitivity, and SEC 10-K risks in Investment Research before considering position changes.",
                    "tradeoff": "DCF estimates are sensitive to discount-rate and terminal cash-flow assumptions rather than short-horizon return timing.",
                    "reversal": "Material shifts in realized gross margins, capital intensity, or benchmark discount rates.",
                    "action_label": f"Research {tk}",
                    "nav_target": "Investment Research",
                    "pre_ticker": tk,
                }
            )
            break

    # 4. Critical Review, Look-Through Governance & Committee Briefing
    items.append(
        {
            "title": "Pooled ETF Look-Through Limitation & Critical Review",
            "finding": "Cross-check modeled CAPM expectations against downside stress and unavailable underlying ETF issuer coverage.",
            "evidence": f"Modeled net return {analytics['modeled_forward']['net_expected_return_pct']:.2f}% vs. 1-Yr 95% VaR {analytics['parametric_downside_risk']['one_year_95_var_pct']:.2f}% ({mandate.get('overall_verdict')}).",
            "consideration": (
                "Run Critical Risk Review in Decision Lab for human governance sign-off. Switching between pooled ETFs (SPY, QQQ, ACWI, LQD) "
                "does NOT automatically resolve missing constituent look-through coverage."
            ),
            "tradeoff": "Committee sign-off must explicitly recognize unmeasured indirect issuer overlap where look-through constituent holdings are unavailable.",
            "reversal": "Supply verified underlying fund constituent weight tables for held pooled ETFs.",
            "action_label": "Run Critical Review",
            "nav_target": "Decision Lab",
            "workflow": "Review investment risks and contradictions",
        }
    )
    return items


def render_portfolio_briefing(bundle: Dict[str, Any]) -> None:
    """
    Render the complete 9-section structured Visual Financial Briefing strictly from
    deterministic engine outputs and validated AI output inside `bundle`.
    """
    portfolio = bundle["portfolio"]
    analytics = bundle["analytics"]
    mandate = bundle["mandate"]
    hist_series = bundle["historical_series"]
    valuations = bundle.get("valuations", {})
    ai_res = bundle.get("ai_result")
    selected_areas = set(bundle.get("selected_areas", []))
    prefs = bundle.get("preferences") or {}

    stale = is_guided_bundle_stale(bundle)
    if stale:
        st.warning("Portfolio holdings or mandate constraints changed after this briefing ran. Re-run 'Generate Analysis' to update calculations.")

    fwd = analytics["modeled_forward"]
    pdr = analytics["parametric_downside_risk"]
    hist = analytics["historical_trailing"]
    tgt_ret = portfolio.constraints.target_net_return_pct or 0.0

    st.markdown('<div id="briefing-results-anchor"></div>', unsafe_allow_html=True)

    # --- SECTION 1: EXECUTIVE OVERVIEW ---
    render_eyebrow_header(
        "Section 1 • Executive Overview",
        f"{portfolio.name} ({portfolio.portfolio_id})",
        f"Data Cutoff: {portfolio.as_of_date} | Mandate: {portfolio.constraints.preset_name}"
        + (f" | Framing Preference: {prefs.get('depth', 'Standard')} ({prefs.get('objective', '')})" if prefs else ""),
        badges=[(mandate["overall_verdict"], "pass" if mandate["mandatory_compliant"] else "fail")],
    )
    if ai_res:
        render_ai_status_header(ai_res, is_stale=stale)

    render_kpi_row(
        [
            {"label": "Total Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": f"Cash Cushion: {fmt_pct(analytics['cash_weight_pct'])}", "tone": "info"},
            {"label": "Expected Annual Net Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": f"Gross {fmt_pct(fwd['gross_expected_return_pct'])} less {fmt_bps(fwd['total_fee_drag_bps'])}", "tone": "pass" if fwd["net_expected_return_pct"] >= tgt_ret else "warn"},
            {"label": "Expected Annual Gain", "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0, signed=True), "sub": "CAPM forward estimate", "tone": "pass" if fwd["expected_annual_dollar_gain"] >= 0 else "fail"},
        ]
    )
    render_kpi_row(
        [
            {"label": "Annualized Volatility", "value": fmt_pct(fwd["annualized_volatility_pct"]), "sub": "Covariance-modeled std dev", "tone": "muted"},
            {"label": "Forward Sharpe Ratio", "value": fmt_ratio(fwd["forward_sharpe_ratio"]), "sub": f"Over FEDFUNDS {fwd['capm_params']['cash_rate_fedfunds_pct']:.2f}%", "tone": "info"},
            {"label": "1-Year 95% Parametric VaR", "value": fmt_pct(pdr["one_year_95_var_pct"]), "sub": f"5th Pct Return: {fmt_pct(pdr['fifth_percentile_net_return_pct'])}", "tone": "warn"},
        ]
    )

    # --- SECTION 2: EXECUTIVE ASSESSMENT ---
    st.subheader("2. Executive Assessment")
    parsed_ai = ai_res["envelope"].parsed_json if (ai_res and ai_res.get("envelope")) else None
    if parsed_ai:
        with st.container(border=True):
            render_safe_md(parsed_ai.get("beginner_summary", ""))
    elif ai_res:
        render_manual_protocol_fallback(ai_res, "briefing_pa")

    strengths, weaknesses = _derive_strengths_and_weaknesses(analytics, mandate, valuations)
    s_col, w_col = st.columns(2)
    with s_col:
        with st.container(border=True):
            st.markdown(f"<div style='color:{COLORS['positive']};font-weight:600;margin-bottom:0.4rem;'>Key Portfolio Strengths</div>", unsafe_allow_html=True)
            for item in strengths:
                render_safe_md(f"- {item}")
    with w_col:
        with st.container(border=True):
            st.markdown(f"<div style='color:{COLORS['warning']};font-weight:600;margin-bottom:0.4rem;'>Key Weaknesses & Watchouts</div>", unsafe_allow_html=True)
            for item in weaknesses:
                render_safe_md(f"- {item}")

    # --- SECTION 3: PORTFOLIO PERFORMANCE & ALLOCATION ---
    if (
        "Portfolio performance" in selected_areas
        or "Expected returns and potential annual dollar gains" in selected_areas
        or not selected_areas
    ):
        st.subheader("3. Portfolio Performance & Allocation")
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
        with c2:
            st.plotly_chart(chart_asset_class_allocation(analytics), use_container_width=True)

        st.plotly_chart(chart_historical_performance(hist_series), use_container_width=True)
        if hist_series.get("available"):
            st.caption(
                f"Trailing 60M Historical ({hist['benchmark_ticker']} benchmark): CAGR {fmt_pct(hist['historical_cagr_pct'])}, "
                f"Volatility {fmt_pct(hist['historical_ann_volatility_pct'])}, Max Drawdown {fmt_pct(hist['historical_max_drawdown_pct'])}. "
                "Historical back-test performance is separated strictly from forward modeled CAPM estimates."
            )

    # --- SECTION 4: RISK ANALYSIS ---
    if "Risk and diversification" in selected_areas or not selected_areas:
        st.subheader("4. Risk Analysis & Concentration")
        st.plotly_chart(chart_weight_vs_risk_contribution(analytics), use_container_width=True)
        rc = analytics.get("risk_contributions_pct", {})
        weights = analytics.get("weights", {})
        for tkr, r_pct in sorted(rc.items(), key=lambda x: x[1], reverse=True):
            w_pct = weights.get(tkr, 0.0) * 100.0
            if r_pct >= 15.0 and w_pct > 0 and (r_pct / w_pct) >= 2.0:
                st.warning(
                    f"Concentration Insight: {tkr} holds {w_pct:.2f}% of portfolio capital but drives {r_pct:.2f}% of total modeled variance."
                )

    # --- SECTION 5: INVESTMENT RESTRICTION ASSESSMENT (ALWAYS SHOWN) ---
    st.subheader("5. Investment Restriction Assessment")
    cat_map = {
        "MANDATORY": "Mandatory Restriction",
        "OBJECTIVE_PREFERENCE": "Objective / Alert",
        "LOOKTHROUGH_AUDIT": "Look-Through Audit",
    }
    rule_rows = [
        {
            "Restriction": r.get("name"),
            "Category": cat_map.get(str(r.get("category", "")), str(r.get("category", ""))),
            "Actual Value": r.get("actual") if r.get("actual") is not None else "Unavailable",
            "Required Threshold": r.get("limit") if r.get("limit") is not None else "N/A",
            "Status": r.get("status"),
            "Explanation": r.get("detail"),
        }
        for r in mandate.get("rules", [])
    ]
    st.dataframe(pd.DataFrame(rule_rows), use_container_width=True, hide_index=True)
    st.caption(
        "Mandatory policy safeguard: UNAVAILABLE checks (such as pooled ETF underlying issuer look-through) are distinguished from NOT APPLICABLE rules and never treated as PASSED."
    )

    # --- SECTION 6: CORPORATE VALUATION ---
    if "Corporate valuation" in selected_areas or "Individual investment analysis" in selected_areas:
        if valuations:
            st.subheader("6. Corporate Valuation (Held Direct Equities)")
            val_rows = []
            for tk, vdata in valuations.items():
                vr = vdata["valuation"]
                ref = vdata.get("refusal")
                if vr.dcf_supported:
                    val_rows.append(
                        {
                            "Ticker": tk,
                            "Market Price": fmt_currency(vr.market_price, 2),
                            "FCFF Intrinsic Value": fmt_currency(vr.fcff_base_per_share, 2),
                            "Valuation Gap": fmt_pct(vr.dcf_upside_downside_pct, signed=True),
                            "WACC / g": f"{vr.wacc*100:.2f}% / {vr.terminal_growth*100:.2f}%",
                            "Eligibility / Notes": "DCF Supported (gap != 1-yr return)",
                        }
                    )
                else:
                    val_rows.append(
                        {
                            "Ticker": tk,
                            "Market Price": fmt_currency(vr.market_price, 2),
                            "FCFF Intrinsic Value": "UNAVAILABLE",
                            "Valuation Gap": "N/A",
                            "WACC / g": "Refused / Unsupported",
                            "Eligibility / Notes": ref or vr.refusal_reason or UNIVERSE[tk].capabilities.limitation_note,
                        }
                    )
            st.dataframe(pd.DataFrame(val_rows), use_container_width=True, hide_index=True)

    # --- SECTION 7: AI ACTION CONSIDERATIONS ---
    if "Potential portfolio improvements" in selected_areas or not selected_areas:
        st.subheader("7. AI Action Considerations & Next Steps")
        considerations = _build_prioritized_considerations(analytics, mandate, valuations)
        for idx, item in enumerate(considerations):
            with st.container(border=True):
                c_txt, c_act = st.columns([2.6, 1.0])
                with c_txt:
                    st.markdown(f"**{idx + 1}. {item['title']}**")
                    render_safe_md(f"- **Finding:** {item['finding']}")
                    render_safe_md(f"- **Evidence:** {item['evidence']}")
                    render_safe_md(f"- **Potential Consideration:** {item['consideration']}")
                    render_safe_md(f"- **Risk / Trade-Off:** {item['tradeoff']}")
                    render_safe_md(f"- **Reversal Condition:** {item['reversal']}")
                with c_act:
                    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
                    if st.button(item["action_label"], key=f"brief_act_{idx}", use_container_width=True):
                        st.session_state["nav_section"] = item["nav_target"]
                        if item.get("workflow"):
                            st.session_state["decision_lab_workflow"] = item["workflow"]
                        if item.get("nav_target") == "Investment Research" and item.get("pre_ticker"):
                            st.session_state["res_ticker"] = item["pre_ticker"]
                        elif item.get("workflow") == "Simulate a trade" and item.get("pre_ticker"):
                            st.session_state["dl_ts_action"] = item.get("pre_action", "REDUCE")
                            st.session_state["dl_ts_ticker"] = item["pre_ticker"]
                        elif item.get("workflow") == "Stress-test my portfolio" and item.get("pre_ticker"):
                            st.session_state["dl_rc_target_tkr"] = item["pre_ticker"]
                        st.rerun()

    # --- SECTION 8: DETAILED INSTITUTIONAL ANALYSIS (EXPANDABLE) ---
    with st.expander("8. Detailed Institutional Analysis", expanded=False):
        if parsed_ai:
            st.markdown("**Professional Institutional Commentary**")
            render_safe_md(parsed_ai.get("professional_analysis", ""))
            st.markdown("**Mandate Assessment Narrative**")
            render_safe_md(parsed_ai.get("mandate_assessment", ""))
            kme = parsed_ai.get("key_metrics_explained", {})
            if isinstance(kme, dict) and kme:
                st.markdown("**Key Metrics Explained**")
                for mk, mv in kme.items():
                    render_safe_md(f"- **{mk}:** {mv}")
            lims = parsed_ai.get("limitations", [])
            if lims:
                st.markdown("**Disclosed Limitations**")
                for lim in lims:
                    render_safe_md(f"- {lim}")
        else:
            st.info("Institutional narrative appears here once AI Portfolio Analyst returns a validated response.")

    # --- SECTION 9: SOURCES & VALIDATION (EXPANDABLE) ---
    with st.expander("9. Sources, Guardrails & Validation Diagnostics", expanded=False):
        st.markdown("**Mandatory Safeguards Active**")
        for item in MANDATORY_CHECKS_DISCLOSURE:
            st.markdown(f"- {item}")
        if ai_res:
            env = ai_res.get("envelope")
            val = ai_res.get("validation")
            st.write(
                {
                    "portfolio_signature": bundle.get("portfolio_signature"),
                    "ai_route": getattr(env, "response_mode", "N/A"),
                    "model": getattr(env, "model", "N/A"),
                    "validation_status": getattr(val, "status", "N/A"),
                    "validation_errors": getattr(val, "errors", []),
                }
            )
            if env and env.parsed_json:
                st.code(json.dumps(env.parsed_json, indent=2, default=str), language="json")
