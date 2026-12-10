"""
ui/pages/reports.py — Executive Portfolio Committee Briefing & Consistent MD/PDF Export
"""

from __future__ import annotations

import json
import pandas as pd
import streamlit as st

from ai.report_generator import generate_executive_report
from core.mandate_engine import evaluate_mandate
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.universe import UNIVERSE
from ui.analysis_flows import render_progress_status_panel
from ui.charts import (
    chart_historical_performance,
    chart_portfolio_allocation,
    chart_weight_vs_risk_contribution,
)
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_safe_md,
)
from ui.formatting import (
    build_executive_report_pdf,
    build_full_markdown_export,
    build_report_holdings_rows,
    fmt_bps,
    fmt_currency,
    fmt_pct,
    fmt_ratio,
    normalize_report_headings_md,
)
from ui.state import get_slot_staleness


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(portfolio)
    trade_imp = st.session_state.get("last_trade_impact")
    stress_res = st.session_state.get("last_stress_result")
    scen_loss = (
        stress_res.get("portfolio_pct_impact")
        if stress_res and stress_res.get("corporate_validation_passed") and stress_res.get("portfolio_scenario_status") == "COMPUTED"
        else None
    )
    mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=scen_loss)
    corp_res = st.session_state["ai_results"].get("last_corporate_research")
    corp_summary = corp_res["envelope"].parsed_json if (corp_res and corp_res.get("envelope")) else None

    render_eyebrow_header(
        "Committee Documentation",
        "Reports",
        "Assemble an institutional 12-section Executive Portfolio Briefing with matching on-screen, Markdown, and PDF outputs.",
        badges=[
            (f"Data Cutoff: {portfolio.as_of_date}", "info"),
            (mandate["overall_verdict"], "pass" if mandate["mandatory_compliant"] else "fail"),
        ],
    )

    fwd = analytics["modeled_forward"]
    pdr = analytics["parametric_downside_risk"]
    render_kpi_row(
        [
            {"label": "Total Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": f"Cash: {fmt_pct(analytics['cash_weight_pct'])}", "tone": "info"},
            {"label": "Expected Annual Net Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": f"Annual Gain: {fmt_currency(fwd['expected_annual_dollar_gain'], 0, signed=True)}", "tone": "pass" if fwd["net_expected_return_pct"] >= (portfolio.constraints.target_net_return_pct or 0.0) else "warn"},
            {"label": "Volatility & Sharpe", "value": fmt_pct(fwd["annualized_volatility_pct"]), "sub": f"Sharpe {fmt_ratio(fwd['forward_sharpe_ratio'])} | 95% VaR {fmt_pct(pdr['one_year_95_var_pct'])}", "tone": "muted"},
            {"label": "Attached Session Modules", "value": f"Trade: {'Yes' if trade_imp else 'No'} | Stress: {'Yes' if stress_res else 'No'}", "sub": f"10-K Research: {corp_res.get('ticker', 'Yes') if corp_summary else 'No'}", "tone": "muted"},
        ]
    )

    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    r_c1, r_c2 = st.columns([1.5, 2.5])
    with r_c1:
        gen_rep_clicked = st.button("Generate Executive Portfolio Report", type="primary", key="rep_gen_btn", use_container_width=True, disabled=btn_disabled)
    with r_c2:
        st.caption(
            "Generates cleanly from your active portfolio alone; optional trade, stress, and 10-K modules are attached when run and disclosed honestly otherwise."
        )

    if gen_rep_clicked:
        steps = [
            {"label": "Verify Portfolio, Mandate & Evidence Bundle", "status": "Completed", "detail": f"{portfolio.portfolio_id} ({portfolio.as_of_date})"},
            {"label": "AI 12-Section Executive Report Generation", "status": "Running", "detail": ""},
        ]
        st.session_state["ai_in_flight"] = True
        st.session_state["rep_last_error"] = None
        try:
            with st.status("Generating 12-Section Executive Portfolio Report (bounded 90s timeout + validation)...", expanded=True) as rep_status:
                prog = st.empty()
                with prog.container():
                    render_progress_status_panel(steps)

                res = generate_executive_report(
                    portfolio=portfolio,
                    trade_impact=trade_imp,
                    stress_result=stress_res,
                    corporate_research_summary=corp_summary,
                )
                st.session_state["ai_results"]["executive_report"] = res
                if res["envelope"].response_mode == "UNAVAILABLE":
                    steps[1]["status"] = "Unavailable"
                    steps[1]["detail"] = res["envelope"].error_message or "API unavailable"
                    rep_status.update(label="Executive Report Generation Failed (API Unavailable)", state="error", expanded=True)
                elif res["validation"].is_valid:
                    steps[1]["status"] = "Completed"
                    steps[1]["detail"] = f"{res['envelope'].response_mode} | VALID ({res['envelope'].latency_sec or 0:.1f}s)"
                    rep_status.update(label="Executive Portfolio Report Generated & Validated", state="complete", expanded=False)
                else:
                    steps[1]["status"] = "Failed"
                    steps[1]["detail"] = "; ".join(res["validation"].errors)
                    rep_status.update(label="Executive Report Rejected by Grounding Validator", state="error", expanded=True)

                with prog.container():
                    render_progress_status_panel(steps)
                st.session_state["rep_steps"] = steps
        except Exception as exc:
            st.session_state["rep_last_error"] = str(exc)
        finally:
            st.session_state["ai_in_flight"] = False

    if st.session_state.get("rep_last_error"):
        st.error(f"Report generation error: {st.session_state['rep_last_error']}")

    if st.session_state.get("rep_steps") and not gen_rep_clicked:
        render_progress_status_panel(st.session_state["rep_steps"])

    rep = st.session_state["ai_results"].get("executive_report")
    if not rep:
        render_empty_state(
            "No Executive Report Generated Yet",
            "Click 'Generate Executive Portfolio Report' above to assemble a structured briefing covering only verified session analyses.",
        )
        return

    render_ai_status_header(rep, is_stale=get_slot_staleness("executive_report"))
    audit = rep.get("corrective_audit") or {}
    if audit.get("attempted"):
        st.caption(f"Bounded corrective validation retry (1/1): initial={audit.get('initial_errors')} -> final={audit.get('final_status')}.")

    if not rep["validation"].is_valid:
        if st.button("Retry Executive Report Generation", key="rep_retry_btn", type="primary", disabled=bool(st.session_state.get("ai_in_flight", False))):
            st.session_state["ai_results"].pop("executive_report", None)
            st.session_state.pop("rep_steps", None)
            st.rerun()

    parsed = rep["envelope"].parsed_json if rep.get("envelope") else None
    if not parsed:
        render_manual_protocol_fallback(rep, "reports_exec")
        return

    st.info(
        "Governance Notice: AI-generated assessments provide analytical support and do NOT represent a final human committee decision."
    )

    # Shared deterministic summary metrics & mandate table used across screen, .md, and .pdf
    summary_metrics = [
        ("Total Portfolio Value", fmt_currency(analytics["total_value"], 2)),
        ("Cash Cushion", f"{fmt_currency(analytics['cash_balance'], 2)} ({fmt_pct(analytics['cash_weight_pct'])})"),
        ("Modeled Net Expected Return", f"{fmt_pct(fwd['net_expected_return_pct'])} (after {fmt_bps(fwd['total_fee_drag_bps'])} fees)"),
        ("Expected Annual Dollar Gain", fmt_currency(fwd["expected_annual_dollar_gain"], 2, signed=True)),
        ("Annualized Volatility", fmt_pct(fwd["annualized_volatility_pct"])),
        ("Forward Sharpe Ratio", fmt_ratio(fwd["forward_sharpe_ratio"])),
        ("1-Year 95% Parametric VaR", fmt_pct(pdr["one_year_95_var_pct"])),
        ("Mandate Overall Verdict", str(mandate.get("overall_verdict", "UNAVAILABLE"))),
    ]
    cat_map = {
        "MANDATORY": "Mandatory",
        "OBJECTIVE_PREFERENCE": "Objective",
        "LOOKTHROUGH_AUDIT": "Look-Through",
    }
    mandate_rows = [
        {
            "Restriction": r.get("name"),
            "Category": cat_map.get(str(r.get("category", "")), str(r.get("category", ""))),
            "Actual Value": r.get("actual") if r.get("actual") is not None else "Unavailable",
            "Required Threshold": r.get("limit") if r.get("limit") is not None else "N/A",
            "Status": r.get("status"),
        }
        for r in mandate.get("rules", [])
    ]

    st.markdown("#### Plain-English Executive Overview")
    with st.container(border=True):
        render_safe_md(parsed.get("beginner_executive_summary", ""))

    a1, a2 = st.columns(2)
    with a1:
        with st.container(border=True):
            st.markdown("**Conditional Investment Action Consideration**")
            render_safe_md(parsed.get("investment_action_assessment", ""))
    with a2:
        with st.container(border=True):
            st.markdown("**System Readiness Consideration**")
            render_safe_md(f"**{parsed.get('system_readiness_assessment', '')}** — {parsed.get('system_readiness_rationale', '')}")

    # Deterministic visual snapshot & restriction table consistent with briefing
    ch1, ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(chart_portfolio_allocation(analytics), use_container_width=True)
    with ch2:
        st.plotly_chart(chart_weight_vs_risk_contribution(analytics), use_container_width=True)

    hist_series = compute_portfolio_historical_series(portfolio)
    if hist_series.get("available"):
        with st.expander("Historical 60-Month Performance Context (Separated from Forward CAPM)", expanded=False):
            st.plotly_chart(chart_historical_performance(hist_series), use_container_width=True)

    st.markdown("#### Active Investment Restrictions Summary")
    st.dataframe(pd.DataFrame(mandate_rows), use_container_width=True, hide_index=True)

    report_md = str(parsed.get("report_markdown", ""))
    holdings_rows = build_report_holdings_rows(analytics, UNIVERSE)
    export_title = f"Executive Portfolio Report -- {portfolio.name}"
    export_sub = f"Dumont AI Advisor | Portfolio Intelligence AI | Point-in-Time Data Cutoff: {portfolio.as_of_date}"
    export_meta = [
        f"AI Execution Route: {rep['envelope'].response_mode} ({rep['envelope'].model}) | Validation Status: {rep['validation'].status}",
        f"Mandate Policy Preset: {portfolio.constraints.preset_name}",
    ]

    full_md = build_full_markdown_export(
        title=export_title,
        subtitle=export_sub,
        meta_lines=export_meta,
        beginner_summary=str(parsed.get("beginner_executive_summary", "")),
        markdown_body=report_md,
        action_assessment=str(parsed.get("investment_action_assessment", "")),
        readiness_assessment=str(parsed.get("system_readiness_assessment", "")),
        readiness_rationale=str(parsed.get("system_readiness_rationale", "")),
        summary_metrics=summary_metrics,
    )
    pdf_bytes = build_executive_report_pdf(
        title=export_title,
        subtitle=export_sub,
        meta_lines=export_meta,
        beginner_summary=str(parsed.get("beginner_executive_summary", "")),
        markdown_body=report_md,
        action_assessment=str(parsed.get("investment_action_assessment", "")),
        readiness_assessment=str(parsed.get("system_readiness_assessment", "")),
        readiness_rationale=str(parsed.get("system_readiness_rationale", "")),
        summary_metrics=summary_metrics,
        mandate_rows=mandate_rows,
        holdings_rows=holdings_rows,
    )

    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Markdown (.md)",
            data=full_md.encode("utf-8"),
            file_name=f"Executive_Report_{portfolio.portfolio_id}_{portfolio.as_of_date}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with d2:
        if pdf_bytes:
            st.download_button(
                "Download PDF (.pdf)",
                data=pdf_bytes,
                file_name=f"Executive_Report_{portfolio.portfolio_id}_{portfolio.as_of_date}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            st.caption("PDF export requires optional ReportLab package; Markdown download available.")

    st.divider()
    st.markdown("#### Detailed 12-Section Investment Committee Briefing")
    with st.container(border=True):
        render_safe_md(normalize_report_headings_md(report_md))

    with st.expander("Sources & Technical Report Validation Diagnostics", expanded=False):
        st.write(
            {
                "portfolio_signature": rep.get("portfolio_signature"),
                "route": rep["envelope"].response_mode,
                "model": rep["envelope"].model,
                "validation_status": rep["validation"].status,
                "errors": rep["validation"].errors,
            }
        )
        st.code(json.dumps(parsed, indent=2, default=str), language="json")
