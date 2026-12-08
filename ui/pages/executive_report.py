"""
ui/pages/executive_report.py — Institutional Executive Portfolio Report & Markdown/PDF Export
"""

from __future__ import annotations

import streamlit as st

from ai.report_generator import generate_executive_report
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_page_header,
)
from ui.formatting import build_executive_report_pdf, fmt_currency, fmt_pct
from ui.state import get_slot_staleness


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    trade_imp = st.session_state.get("last_trade_impact")
    stress_res = st.session_state.get("last_stress_result")
    corp_res = st.session_state["ai_results"].get("last_corporate_research")
    corp_summary = corp_res["envelope"].parsed_json if (corp_res and corp_res.get("envelope")) else None

    render_page_header(
        "Executive Report",
        "Decision-ready executive briefing uniting deterministic portfolio analytics, corporate valuation evidence, trade impacts, and AI diagnostics.",
        badges=[(f"Cutoff: {portfolio.as_of_date}", "info")],
    )

    render_kpi_row(
        [
            {"label": "Active Portfolio", "value": portfolio.name, "sub": fmt_currency(portfolio.total_value, 0), "tone": "info"},
            {"label": "Simulated Trade Attached", "value": "YES" if trade_imp else "NONE", "sub": f"{trade_imp.action} {trade_imp.ticker}" if trade_imp else "Simulate in Trade Simulator if desired", "tone": "pass" if trade_imp else "muted"},
            {"label": "Stress Test Attached", "value": stress_res.get("portfolio_scenario_status", "COMPUTED") if stress_res else "NONE", "sub": fmt_pct(stress_res.get("portfolio_pct_impact"), signed=True) if (stress_res and stress_res.get("portfolio_pct_impact") is not None) else "Run in Risk Center if desired", "tone": "pass" if stress_res else "muted"},
            {"label": "10-K AI Research Attached", "value": corp_res.get("ticker", "YES") if corp_summary else "NONE", "sub": "Included automatically when run", "tone": "pass" if corp_summary else "muted"},
        ]
    )

    btn_disabled = bool(st.session_state.get("ai_in_flight", False))
    if st.button("Generate Executive Portfolio Summary", type="primary", key="rep_gen_btn", disabled=btn_disabled):
        st.session_state["ai_in_flight"] = True
        try:
            with st.spinner("Synthesizing structured multi-section Executive Portfolio Summary..."):
                res = generate_executive_report(
                    portfolio=portfolio,
                    trade_impact=trade_imp,
                    stress_result=stress_res,
                    corporate_research_summary=corp_summary,
                )
                st.session_state["ai_results"]["executive_report"] = res
        finally:
            st.session_state["ai_in_flight"] = False

    rep = st.session_state["ai_results"].get("executive_report")
    if not rep:
        render_empty_state(
            "No Executive Report Generated Yet",
            "Click 'Generate Executive Portfolio Summary' to compile an institutional report grounded in your active portfolio and session evidence.",
        )
        return

    render_ai_status_header(rep, is_stale=get_slot_staleness("executive_report"))
    parsed = rep["envelope"].parsed_json if rep.get("envelope") else None
    if not parsed:
        render_manual_protocol_fallback(rep, "executive_report")
        return

    st.subheader("Plain-English Executive Takeaway")
    st.info(parsed.get("beginner_executive_summary", ""))

    a1, a2 = st.columns(2)
    with a1:
        st.markdown("**Investment Action Assessment**")
        st.write(parsed.get("investment_action_assessment", ""))
    with a2:
        st.markdown("**System Readiness Assessment**")
        st.write(f"**{parsed.get('system_readiness_assessment', '')}** — {parsed.get('system_readiness_rationale', '')}")

    report_md = str(parsed.get("report_markdown", ""))
    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Report (.md)",
            data=report_md.encode("utf-8"),
            file_name=f"Executive_Report_{portfolio.portfolio_id}_{portfolio.as_of_date}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with d2:
        pdf_bytes = build_executive_report_pdf(
            title=f"Executive Portfolio Report — {portfolio.name}",
            subtitle=f"Portfolio ID: {portfolio.portfolio_id} | As-Of Cutoff: {portfolio.as_of_date}",
            meta_lines=[
                f"Execution Route: {rep['envelope'].response_mode} | Validation: {rep['validation'].status}",
                f"Model: {rep['envelope'].model} | Portfolio Signature: {rep.get('portfolio_signature', '')}",
            ],
            beginner_summary=str(parsed.get("beginner_executive_summary", "")),
            markdown_body=report_md,
            action_assessment=str(parsed.get("investment_action_assessment", "")),
            readiness_assessment=str(parsed.get("system_readiness_assessment", "")),
            readiness_rationale=str(parsed.get("system_readiness_rationale", "")),
        )
        if pdf_bytes:
            st.download_button(
                "Download Report (.pdf)",
                data=pdf_bytes,
                file_name=f"Executive_Report_{portfolio.portfolio_id}_{portfolio.as_of_date}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            st.caption("PDF export unavailable (ReportLab package not installed); Markdown download ready.")

    st.divider()
    st.subheader("Full Structured Institutional Briefing")
    st.markdown(report_md)
