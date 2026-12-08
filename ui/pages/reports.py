"""
ui/pages/reports.py — Executive Portfolio Briefing Document & Markdown/PDF Export
"""

from __future__ import annotations

import json
import streamlit as st

from ai.report_generator import generate_executive_report
from core.mandate_engine import evaluate_mandate
from core.portfolio_engine import analyze_portfolio
from ui.analysis_flows import render_progress_status_panel
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_safe_md,
)
from ui.formatting import build_executive_report_pdf, fmt_currency, fmt_pct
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
        "Assemble an institutional 12-section Executive Portfolio Report grounded strictly in verified session outputs.",
        badges=[
            (f"Data Cutoff: {portfolio.as_of_date}", "info"),
            (mandate["overall_verdict"], "pass" if mandate["mandatory_compliant"] else "fail"),
        ],
    )

    render_kpi_row(
        [
            {"label": "Active Portfolio", "value": portfolio.name, "sub": fmt_currency(portfolio.total_value, 0), "tone": "info"},
            {"label": "Trade Simulation", "value": f"{trade_imp.action} {trade_imp.ticker}" if trade_imp else "NONE", "sub": "Attached from Decision Lab" if trade_imp else "Optional", "tone": "pass" if trade_imp else "muted"},
            {"label": "Stress Test", "value": stress_res.get("portfolio_scenario_status", "COMPUTED") if stress_res else "NONE", "sub": fmt_pct(stress_res.get("portfolio_pct_impact"), signed=True) if (stress_res and stress_res.get("portfolio_pct_impact") is not None) else "Optional", "tone": "pass" if stress_res else "muted"},
            {"label": "10-K AI Research", "value": corp_res.get("ticker", "ATTACHED") if corp_summary else "NONE", "sub": "Attached automatically when run", "tone": "pass" if corp_summary else "muted"},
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
            {"label": "Verify Portfolio, Trade & Stress Evidence Bundle", "status": "Completed", "detail": f"{portfolio.portfolio_id} ({portfolio.as_of_date})"},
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

    st.subheader("Plain-English Executive Overview")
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

    report_md = str(parsed.get("report_markdown", ""))
    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Markdown (.md)",
            data=report_md.encode("utf-8"),
            file_name=f"Executive_Report_{portfolio.portfolio_id}_{portfolio.as_of_date}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with d2:
        pdf_bytes = build_executive_report_pdf(
            title=f"Executive Portfolio Report — {portfolio.name}",
            subtitle=f"Portfolio ID: {portfolio.portfolio_id} | Data Cutoff: {portfolio.as_of_date}",
            meta_lines=[
                f"Execution Route: {rep['envelope'].response_mode} | Validation: {rep['validation'].status}",
                f"Model: {rep['envelope'].model} | Signature: {rep.get('portfolio_signature', '')}",
            ],
            beginner_summary=str(parsed.get("beginner_executive_summary", "")),
            markdown_body=report_md,
            action_assessment=str(parsed.get("investment_action_assessment", "")),
            readiness_assessment=str(parsed.get("system_readiness_assessment", "")),
            readiness_rationale=str(parsed.get("system_readiness_rationale", "")),
        )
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
    with st.container(border=True):
        render_safe_md(report_md)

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
