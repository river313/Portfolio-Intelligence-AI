"""
ui/pages/ai_workspace.py — AI-First Workspace: Ask AI -> Customize -> Execute -> Briefing

Integrates compact KPIs, conversational Q&A, bounded NL workflow routing into
Decision Lab / Investment Research / Guided Portfolio Briefing, dynamic portfolio
checklist + live step progress, structured 9-section Visual Financial Briefing,
live risk/mandate alerts, and collapsible charts & holdings.
"""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from ai.portfolio_analyst import answer_portfolio_question
from ai.workflow_router import detect_analytical_workflow_route
from core.mandate_engine import evaluate_mandate
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.universe import UNIVERSE
from ui.analysis_flows import (
    execute_portfolio_guided_analysis,
    render_guided_configuration_panel,
    render_progress_status_panel,
)
from ui.briefing import render_portfolio_briefing
from ui.charts import (
    chart_asset_class_allocation,
    chart_historical_performance,
    chart_portfolio_allocation,
)
from ui.components import (
    render_ai_status_header,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_safe_md,
)
from ui.formatting import (
    fmt_bps,
    fmt_currency,
    fmt_pct,
    fmt_ratio,
    fmt_shares,
)
from ui.state import get_active_signature
from ui.theme import COLORS

QUICK_PROMPTS = [
    "Why is my portfolio failing its issuer limit right now?",
    "Analyze my portfolio performance, risk, and restrictions",
    "What happens if I buy $50,000 more of IREN?",
    "Research IREN valuation, 10-K risks, and sensitivity",
]


def _render_portfolio_intelligence_alerts(analytics: dict, mandate: dict) -> None:
    """Render live deterministic risk & restriction callouts derived purely from engine outputs."""
    st.markdown('<div class="pi-section-label">Portfolio Intelligence Alerts</div>', unsafe_allow_html=True)
    alerts_rendered = 0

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

    for r in mandate.get("rules", []):
        if r.get("status") == "FAIL":
            alerts_rendered += 1
            is_mand = r.get("category") == "MANDATORY"
            cls = "pi-alert-row pi-alert-row-fail" if is_mand else "pi-alert-row"
            clr = COLORS["negative"] if is_mand else COLORS["warning"]
            title_lbl = "Investment Restriction Breach" if is_mand else "Objective Alert"
            act_val = r.get("actual") if r.get("actual") is not None else "Unavailable"
            lim_val = r.get("limit") if r.get("limit") is not None else "N/A"
            st.markdown(
                f"""
                <div class="{cls}">
                  <div style="font-weight:600;color:{clr};font-size:0.9rem;">{html.escape(title_lbl)} — {html.escape(str(r.get('name', '')))}</div>
                  <div style="color:{COLORS['text_primary']};font-size:0.86rem;margin-top:0.18rem;">
                    Actual: {html.escape(str(act_val))} vs. Threshold: {html.escape(str(lim_val))}. {html.escape(str(r.get('detail', '')))}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if alerts_rendered == 0:
        st.success("No active concentration distortions or policy breaches detected on direct holdings.")


def _route_user_request(query: str, portfolio) -> None:
    """Route analytical intents to appropriate guided workspaces, keeping simple Q&A inline."""
    route_info = detect_analytical_workflow_route(query, portfolio)
    route = route_info["route"]

    if route == "TRADE_SIMULATION":
        ti = route_info["trade_intent"]
        st.session_state["pending_workflow_intent"] = ti
        st.session_state["routed_trade_simulation"] = None
        if ti.get("action") in {"BUY", "INCREASE", "SELL", "REDUCE"}:
            st.session_state["dl_ts_action"] = ti["action"]
        if ti.get("ticker"):
            st.session_state["dl_ts_ticker"] = ti["ticker"]
        if ti.get("amount"):
            st.session_state["dl_ts_mode"] = ti.get("amount_mode", "dollars")
            st.session_state["dl_ts_amount"] = max(1.0, min(500_000_000.0, float(ti["amount"])))
        if ti.get("funding_source"):
            st.session_state["dl_ts_fund_src"] = ti["funding_source"]
        st.session_state["decision_lab_workflow"] = "Simulate a trade"
        st.session_state["nav_section"] = "Decision Lab"
        st.rerun()

    if route == "RISK_ANALYSIS":
        if route_info.get("ticker"):
            st.session_state["dl_rc_target_tkr"] = route_info["ticker"]
        st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
        st.session_state["nav_section"] = "Decision Lab"
        st.rerun()

    if route == "CORPORATE_RESEARCH":
        if route_info.get("ticker"):
            st.session_state["res_ticker"] = route_info["ticker"]
        st.session_state["nav_section"] = "Investment Research"
        st.rerun()

    if route == "EXECUTIVE_REPORT":
        st.session_state["nav_section"] = "Reports"
        st.rerun()

    if route == "COMPREHENSIVE_PORTFOLIO":
        st.session_state["guided_portfolio_active"] = True
        st.rerun()

    # SIMPLE_QA -> Execute grounded Ask Your Portfolio inline
    st.session_state["ai_in_flight"] = True
    try:
        with st.spinner("Checking verified analytics, returns, and mandate compliance..."):
            qa_res = answer_portfolio_question(portfolio, query)
            st.session_state["ai_results"]["ask_portfolio"] = qa_res
            st.session_state["assistant_history"].insert(0, {"question": query, "result": qa_res})
            st.session_state["assistant_history"] = st.session_state["assistant_history"][:6]
    finally:
        st.session_state["ai_in_flight"] = False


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
        f"{portfolio.name} — Ask a question, configure a guided analysis, or review visual results as of {portfolio.as_of_date}.",
        badges=[
            (portfolio.constraints.preset_name, "info"),
            (verdict, verdict_tone),
        ],
    )

    fwd = analytics["modeled_forward"]
    pdr = analytics["parametric_downside_risk"]
    tgt_ret = portfolio.constraints.target_net_return_pct or 0.0

    render_kpi_row(
        [
            {"label": "Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": f"Cash Cushion: {fmt_pct(analytics['cash_weight_pct'])}", "tone": "muted"},
            {"label": "Expected Annual Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": f"Net after {fmt_bps(fwd['total_fee_drag_bps'])} fee drag", "tone": "pass" if fwd["net_expected_return_pct"] >= tgt_ret else "warn"},
            {"label": "Expected Annual Gain", "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0), "sub": "CAPM modeled estimate", "tone": "pass" if fwd["expected_annual_dollar_gain"] >= 0 else "fail"},
            {"label": "Annual Volatility", "value": fmt_pct(fwd["annualized_volatility_pct"]), "sub": f"Sharpe {fmt_ratio(fwd['forward_sharpe_ratio'])} | 95% VaR {fmt_pct(pdr['one_year_95_var_pct'])}", "tone": "muted"},
        ]
    )

    # --- Centerpiece: Conversational AI Composer ---
    st.session_state.setdefault("ws_question_box", "")
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    with st.container(border=True):
        st.markdown("#### Your AI investment analyst")
        st.caption(
            "Ask a factual question for a quick answer, or request a portfolio analysis, trade test (e.g., 'What happens if I buy $50,000 more of IREN?'), risk review, or company research."
        )
        with st.form("ws_ai_chat_form", clear_on_submit=False):
            prompt_val = st.text_area(
                "Ask AI",
                placeholder="Ask anything about your portfolio or describe an investment decision to explore...",
                height=82,
                label_visibility="collapsed",
                key="ws_question_box",
            )
            c_l, c_r = st.columns([2.8, 0.9])
            with c_l:
                st.caption(f"Grounded strictly in engine data as of {portfolio.as_of_date} • Session-based memory")
            with c_r:
                ask_submitted = st.form_submit_button("Ask AI", type="primary", use_container_width=True, disabled=btn_disabled)

        st.caption("Quick prompts:")
        sq_cols = st.columns(2)
        for idx, q_txt in enumerate(QUICK_PROMPTS):
            with sq_cols[idx % 2]:
                if st.button(q_txt, key=f"ws_sq_{idx}", use_container_width=True, disabled=btn_disabled):
                    _route_user_request(q_txt, portfolio)

    if ask_submitted and prompt_val.strip():
        _route_user_request(prompt_val.strip(), portfolio)

    # --- Quick Action Grid ---
    st.markdown('<div class="pi-section-label">Explore Your Portfolio</div>', unsafe_allow_html=True)
    e1, e2 = st.columns(2)
    with e1:
        with st.container(border=True):
            st.markdown("**Analyze my portfolio**")
            st.caption("Customize scope, run verified engines, and review a 9-section visual briefing.")
            if st.button("Configure Portfolio Analysis", key="ws_act_analyze", type="primary", use_container_width=True, disabled=btn_disabled):
                st.session_state["guided_portfolio_active"] = True
                st.rerun()

        with st.container(border=True):
            st.markdown("**Understand my risk**")
            st.caption("Concentration skew, horizontal risk attribution, VaR, and stress testing.")
            if st.button("Open Risk & Stress Lab", key="ws_act_risk", use_container_width=True):
                st.session_state["nav_section"] = "Decision Lab"
                st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
                st.rerun()

    with e2:
        with st.container(border=True):
            st.markdown("**Simulate a trade**")
            st.caption("Pre-trade vs. post-trade return, volatility, cash conservation, and mandate impact.")
            if st.button("Open Trade Simulator", key="ws_act_trade", use_container_width=True):
                st.session_state["nav_section"] = "Decision Lab"
                st.session_state["decision_lab_workflow"] = "Simulate a trade"
                st.rerun()

        with st.container(border=True):
            st.markdown("**Research an investment**")
            st.caption("Audited SEC 10-K financials, DCF intrinsic value, sensitivity, and scenario bridge.")
            if st.button("Open Investment Research", key="ws_act_research", use_container_width=True):
                st.session_state["nav_section"] = "Investment Research"
                st.rerun()

    if st.button("Generate an executive report", key="ws_act_report", use_container_width=True):
        st.session_state["nav_section"] = "Reports"
        st.rerun()

    # --- Guided Portfolio Analysis Checklist, Progress & 9-Section Visual Briefing ---
    bundle = st.session_state.get("guided_portfolio_bundle")
    if st.session_state.get("guided_portfolio_active") or bundle:
        st.divider()
        st.subheader("Guided Portfolio Analysis")
        cfg_res = render_guided_configuration_panel("portfolio_analysis", prefix="ws_gp", show_preferences=True)

        g1, g2, g3 = st.columns([1.4, 1.0, 0.9])
        with g1:
            gen_clicked = st.button("Generate Analysis", type="primary", key="ws_gp_run_btn", use_container_width=True, disabled=btn_disabled)
        with g2:
            force_fresh = st.checkbox("Force fresh AI call (bypass cache)", value=False, key="ws_gp_force_ai")
        with g3:
            if bundle:
                st.markdown(
                    '<a href="#briefing-results-anchor" style="display:inline-block;width:100%;text-align:center;padding:0.44rem 0.75rem;'
                    'background:#1E293B;color:#F8FAFC;border:1px solid rgba(148,163,184,0.3);border-radius:8px;text-decoration:none;font-size:0.88rem;font-weight:500;">View Results ↓</a>',
                    unsafe_allow_html=True,
                )

        if gen_clicked:
            st.session_state["ai_in_flight"] = True
            st.session_state["ws_gp_last_error"] = None
            try:
                with st.status("Running Portfolio Engines & Grounded AI Analysis...", expanded=True) as run_status:
                    progress_slot = st.empty()

                    def _on_progress(step_list):
                        with progress_slot.container():
                            render_progress_status_panel(step_list)

                    new_bundle = execute_portfolio_guided_analysis(
                        portfolio=portfolio,
                        selected_areas=cfg_res["selected_areas"],
                        preferences=cfg_res["preferences"],
                        force_refresh_ai=force_fresh,
                        progress_callback=_on_progress,
                    )
                    st.session_state["guided_portfolio_bundle"] = new_bundle
                    bundle = new_bundle
                    ai_step = new_bundle["execution_steps"][-1]
                    if ai_step["status"] == "Completed":
                        run_status.update(label="Portfolio Analysis Completed — Briefing Ready Below", state="complete", expanded=False)
                    elif ai_step["status"] == "Unavailable":
                        run_status.update(label="Deterministic Engines Complete — Live AI Unavailable", state="error", expanded=True)
                    else:
                        run_status.update(label=f"Analysis Completed with AI Notice ({ai_step['status']})", state="error", expanded=True)
            except Exception as exc:
                st.session_state["ws_gp_last_error"] = str(exc)
            finally:
                st.session_state["ai_in_flight"] = False

        if st.session_state.get("ws_gp_last_error"):
            st.error(f"Could not complete analysis: {st.session_state['ws_gp_last_error']}")
            if st.button("Retry Analysis", key="ws_gp_retry_err_btn", type="primary"):
                st.session_state["ws_gp_last_error"] = None
                st.rerun()

        if bundle:
            render_progress_status_panel(bundle.get("execution_steps", []))
            ai_step = (bundle.get("execution_steps") or [{}])[-1]
            if ai_step.get("status") in ("Failed", "Unavailable"):
                st.error(f"AI Synthesis status: {ai_step.get('status')} — {ai_step.get('detail', '')}")
                if st.button("Retry AI Synthesis (Fresh Attempt)", key="ws_gp_retry_ai_btn", type="primary", disabled=bool(st.session_state.get("ai_in_flight", False))):
                    st.session_state["ai_in_flight"] = True
                    try:
                        with st.status("Retrying Portfolio Analyst...", expanded=True):
                            bundle = execute_portfolio_guided_analysis(
                                portfolio=portfolio,
                                selected_areas=cfg_res["selected_areas"],
                                preferences=cfg_res["preferences"],
                                force_refresh_ai=True,
                            )
                            st.session_state["guided_portfolio_bundle"] = bundle
                    finally:
                        st.session_state["ai_in_flight"] = False
                    st.rerun()
            st.divider()
            render_portfolio_briefing(bundle)

    # --- Conversational Simple Q&A History ---
    hist = st.session_state.get("assistant_history", [])
    if hist:
        st.divider()
        st.markdown('<div class="pi-section-label">Recent Q&A Thread</div>', unsafe_allow_html=True)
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
                        f"Bounded corrective validation retry (1/1): initial={audit.get('initial_errors')} -> final={audit.get('final_status')}."
                    )
                parsed = res["envelope"].parsed_json if res.get("envelope") else None
                if parsed:
                    render_safe_md(f"**Direct Answer:** {parsed.get('direct_answer', '')}")
                    render_safe_md(f"**Plain-English Explanation:** {parsed.get('beginner_explanation', '')}")
                    cited = parsed.get("cited_tickers", [])
                    if cited:
                        st.caption("Referenced Securities: " + ", ".join(str(x) for x in cited))
                    if parsed.get("missing_calculations_or_inputs"):
                        st.caption(f"Missing Inputs / Scope: {parsed['missing_calculations_or_inputs']}")
                else:
                    render_manual_protocol_fallback(res, f"ws_ask_{idx}")

    # --- Automatic Alerts + Collapsible Charts & Holdings (if not already shown inside full briefing) ---
    if not bundle:
        _render_portfolio_intelligence_alerts(analytics, mandate)
        with st.expander("Portfolio Charts & Detailed Holdings", expanded=False):
            c1, c2 = st.columns(2)
            with c1:
                st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
            with c2:
                st.plotly_chart(chart_asset_class_allocation(analytics), use_container_width=True)

            series = compute_portfolio_historical_series(portfolio)
            st.plotly_chart(chart_historical_performance(series), use_container_width=True)

            rows = [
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
                for pos in analytics["positions"]
            ]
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
