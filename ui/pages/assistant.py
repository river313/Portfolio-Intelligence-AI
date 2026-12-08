"""
ui/pages/assistant.py — Grounded Ask Your Portfolio, AI Portfolio Analyst & Critical Reviewer
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.portfolio_analyst import answer_portfolio_question, generate_portfolio_analysis
from ai.risk_analyst import generate_critical_review
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_manual_protocol_fallback,
    render_page_header,
)
from ui.state import get_active_signature, get_slot_staleness


SUGGESTED_QUESTIONS = [
    "Why is my portfolio failing or passing its mandate constraints right now?",
    "Which holdings contribute most to overall portfolio volatility relative to their weight?",
    "How would raising IREN or AAPL exposure affect issuer concentration and liquidity?",
    "What critical data limitations (like ETF look-through) affect my current risk reading?",
]


def render() -> None:
    portfolio = st.session_state["active_portfolio"]

    render_page_header(
        "AI Investment Assistant",
        "Ask portfolio questions grounded strictly in verified calculations, or request full AI Portfolio & Critical Review diagnostics.",
        badges=[(f"Active Portfolio: {portfolio.name}", "info")],
    )

    tabs = st.tabs(["Ask Your Portfolio", "AI Portfolio Analyst", "AI Critical Reviewer"])
    btn_disabled = bool(st.session_state.get("ai_in_flight", False))

    # --- TAB 1: Ask Your Portfolio ---
    with tabs[0]:
        st.caption("Ask any natural-language question about holdings, weights, expected returns, volatility, fees, or mandate rules.")
        s_cols = st.columns(2)
        for idx, q_text in enumerate(SUGGESTED_QUESTIONS):
            with s_cols[idx % 2]:
                if st.button(q_text, key=f"asst_sug_{idx}", disabled=btn_disabled, use_container_width=True):
                    st.session_state["asst_prefill_q"] = q_text

        with st.form("asst_qa_form", clear_on_submit=False):
            question = st.text_area(
                "Your Portfolio Question",
                value=st.session_state.get("asst_prefill_q", ""),
                placeholder="Example: What happens to my cash floor and volatility if I sell half of SPY?",
                height=90,
            )
            submitted = st.form_submit_button("Ask AI Analyst", type="primary", disabled=btn_disabled)

        if submitted and question.strip():
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Checking verified analytics, CAPM assumptions, and mandate metrics..."):
                    res = answer_portfolio_question(portfolio, question.strip())
                    st.session_state["ai_results"]["ask_portfolio"] = res
                    st.session_state["assistant_history"].insert(0, {"question": question.strip(), "result": res})
                    st.session_state["assistant_history"] = st.session_state["assistant_history"][:5]
            finally:
                st.session_state["ai_in_flight"] = False

        hist = st.session_state.get("assistant_history", [])
        if not hist:
            render_empty_state(
                "Ready for Your Question",
                "Select a prompt suggestion or ask a custom question above. Every answer is citation-checked against active portfolio figures.",
            )
        else:
            for idx, entry in enumerate(hist):
                with st.container(border=True):
                    st.markdown(f"**Question:** {entry['question']}")
                    res = entry["result"]
                    is_stale = res.get("portfolio_signature") != get_active_signature()
                    render_ai_status_header(res, is_stale=is_stale)
                    parsed = res["envelope"].parsed_json if res.get("envelope") else None
                    if parsed:
                        st.markdown("**Direct Answer**")
                        st.write(parsed.get("direct_answer", ""))
                        st.markdown("**Plain-English Explanation**")
                        st.info(parsed.get("beginner_explanation", ""))
                        cited = parsed.get("cited_tickers", [])
                        if cited:
                            st.caption("Cited Securities: " + ", ".join(str(x) for x in cited))
                        missing = parsed.get("missing_calculations_or_inputs", "")
                        if missing:
                            st.caption(f"Missing Inputs / Scope Notes: {missing}")
                    else:
                        render_manual_protocol_fallback(res, f"ask_{idx}")

    # --- TAB 2: AI Portfolio Analyst ---
    with tabs[1]:
        if st.button("Generate Full AI Portfolio Analysis", type="primary", key="asst_pa_btn", disabled=btn_disabled):
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Generating institutional and beginner-friendly portfolio assessment..."):
                    res = generate_portfolio_analysis(portfolio)
                    st.session_state["ai_results"]["portfolio_analysis"] = res
            finally:
                st.session_state["ai_in_flight"] = False

        pa = st.session_state["ai_results"].get("portfolio_analysis")
        if not pa:
            render_empty_state("No Full Portfolio Analysis Yet", "Click 'Generate Full AI Portfolio Analysis' above to evaluate the active portfolio.")
        else:
            render_ai_status_header(pa, is_stale=get_slot_staleness("portfolio_analysis"))
            parsed = pa["envelope"].parsed_json if pa.get("envelope") else None
            if parsed:
                st.markdown("**Plain-English Summary**")
                st.info(parsed.get("beginner_summary", ""))
                st.markdown("**Institutional Analysis**")
                st.write(parsed.get("professional_analysis", ""))
                kme = parsed.get("key_metrics_explained", {})
                if isinstance(kme, dict) and kme:
                    st.markdown("**Key Metrics Explained**")
                    st.dataframe(pd.DataFrame([{"Metric": k, "Interpretation": v} for k, v in kme.items()]), use_container_width=True, hide_index=True)
                st.markdown("**Mandate Assessment**")
                st.write(parsed.get("mandate_assessment", ""))
                c1, c2 = st.columns(2)
                with c1:
                    st.markdown("**Concentration & Risk Drivers**")
                    for d in parsed.get("concentration_and_risk_drivers", []):
                        st.markdown(f"- {d}")
                with c2:
                    st.markdown("**Model & Data Limitations**")
                    for lim in parsed.get("limitations", []):
                        st.markdown(f"- {lim}")
            else:
                render_manual_protocol_fallback(pa, "asst_pa")

    # --- TAB 3: AI Critical Reviewer ---
    with tabs[2]:
        trade_imp = st.session_state.get("last_trade_impact")
        stress_res = st.session_state.get("last_stress_result")
        st.caption(
            f"Attached Evidence — Trade Simulation: {'Yes' if trade_imp else 'None'} | "
            f"Stress Test: {'Yes' if stress_res else 'None'}"
        )
        if st.button("Generate Critical Review & Contradiction Audit", type="primary", key="asst_cr_btn", disabled=btn_disabled):
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner("Cross-examining CAPM optimism, corporate valuation gaps, stress losses, and policy guardrails..."):
                    res = generate_critical_review(portfolio, trade_impact=trade_imp, stress_result=stress_res)
                    st.session_state["ai_results"]["critical_review"] = res
            finally:
                st.session_state["ai_in_flight"] = False

        cr = st.session_state["ai_results"].get("critical_review")
        if not cr:
            render_empty_state(
                "No Critical Review Generated Yet",
                "Run a critical review to stress-test bullish assumptions against DCF downside, SEC risks, and binding mandate limits.",
            )
        else:
            render_ai_status_header(cr, is_stale=get_slot_staleness("critical_review"))
            parsed = cr["envelope"].parsed_json if cr.get("envelope") else None
            if parsed:
                st.markdown("**Overall Critical Stance**")
                st.warning(parsed.get("overall_critical_stance", ""))
                contras = parsed.get("identified_contradictions", [])
                if contras:
                    st.markdown("**Identified Contradictions & Evidence Conflict**")
                    rows = []
                    for c in contras:
                        if isinstance(c, dict):
                            rows.append(
                                {
                                    "Issue": c.get("title", ""),
                                    "Side A Evidence": c.get("side_a_evidence", ""),
                                    "Side B Evidence": c.get("side_b_evidence", ""),
                                    "Resolution Needed": c.get("resolution_needed", ""),
                                }
                            )
                        else:
                            rows.append({"Issue": str(c), "Side A Evidence": "", "Side B Evidence": "", "Resolution Needed": ""})
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

                c1, c2 = st.columns(2)
                with c1:
                    st.markdown("**Thesis Challenges**")
                    for ch in parsed.get("thesis_challenges", []):
                        st.markdown(f"- {ch}")
                with c2:
                    st.markdown("**Mandatory Guardrail Summary**")
                    st.write(parsed.get("mandatory_guardrail_summary", ""))
            else:
                render_manual_protocol_fallback(cr, "asst_cr")
