"""
ui/pages/ai_workspace.py — Two-State Conversational Workspace for Dumont AI Advisor

State A (Initial Landing Workspace):
  - Dumont AI Advisor branding, active portfolio & cutoff, compact 4-card KPI summary
  - Centered conversational input (`ws_question_box`) + Ask AI button (`ws_ask_btn`)
  - Pre-widget `on_click` shortcuts (`ws_pill_*`, `ws_card_*`) that populate without auto-executing

State B (Active Conversation):
  - Clean transition removing landing KPI header and suggested-analysis cards grid
  - Chronological `st.chat_message` thread preserving each turn's inputs, charts, tables,
    risks, inline clarification prompts, follow-up actions, and explicit portfolio apply gates
  - Real stage-by-stage progress indicator (`0-100%`) tied to orchestration stages
  - Persistent follow-up prompt bar and `New Chat` reset (never mutating `active_portfolio`)
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from ai.client import DEFAULT_MODEL, get_ai_config
from ai.orchestrator import run_conversational_turn
from core.universe import UNIVERSE
from ui.analysis_flows import (
    execute_portfolio_guided_analysis,
    render_guided_configuration_panel,
    render_progress_status_panel,
)
from ui.briefing import render_portfolio_briefing
from ui.cache import cached_analyze_portfolio, cached_evaluate_mandate, cached_portfolio_historical_series
from ui.charts import (
    chart_asset_class_allocation,
    chart_before_after_weights,
    chart_historical_performance,
    chart_portfolio_allocation,
    chart_stress_impacts,
    chart_valuation_comparison,
    chart_weight_vs_risk_contribution,
    chart_withdrawal_sensitivity,
)
from ui.components import render_kpi_row, render_mandate_table, render_safe_md
from ui.formatting import fmt_currency, fmt_pct, fmt_shares
from ui.state import get_active_signature, reset_new_ai_session, set_active_portfolio


SUGGESTED_CARDS = [
    {
        "title": "Analyze my portfolio",
        "desc": "Performance, risk and restrictions",
        "prompt": "Analyze my portfolio performance, risk, and restrictions",
    },
    {
        "title": "Simulate a transaction",
        "desc": "Withdrawals, contributions, buys or sells",
        "prompt": "What happens if I withdraw $250,000?",
    },
    {
        "title": "Stress-test my portfolio",
        "desc": "Interest rates and market shocks",
        "prompt": "What happens if interest rates increase by 100 basis points?",
    },
    {
        "title": "Research a stock",
        "desc": "Valuation and portfolio impact",
        "prompt": "Analyze IREN's valuation and its impact on my portfolio.",
    },
    {
        "title": "Improve my portfolio",
        "desc": "Identify concentration and issuer breaches",
        "prompt": "Why is IREN contributing so much portfolio risk?",
    },
    {
        "title": "Generate a report",
        "desc": "Complete investment committee briefing",
        "prompt": "Generate a complete executive portfolio report.",
    },
]

SAMPLE_PROMPTS = [
    ("Withdraw $250k", "What happens if I withdraw $250,000?"),
    ("Add $100k", "What if I add $100,000?"),
    ("Sell $50k Apple", "What happens if I sell $50,000 of Apple?"),
    ("Rates +100 bps", "What happens if interest rates increase by 100 basis points?"),
    ("Why IREN risk?", "Why is IREN contributing so much portfolio risk?"),
    ("IREN + Portfolio", "Analyze IREN's valuation and its impact on my portfolio."),
]


def _apply_prompt_shortcut(prompt_text: str) -> None:
    """Safely populate `ws_question_box` before widget instantiation without auto-executing."""
    st.session_state["ws_question_box"] = prompt_text


def _sync_shared_artifacts(turn: Dict[str, Any], route: str, clarify_override: Optional[Dict[str, Any]] = None) -> None:
    """Keep shared session state synchronized for cross-page inspection (`My Portfolio`, `Reports`) & tests."""
    arts = turn.get("raw_artifacts") or {}
    if "cashflow_impact" in arts:
        st.session_state["last_cashflow_impact"] = arts["cashflow_impact"]
        st.session_state["last_withdrawal_sens"] = {"rows": arts.get("sensitivity_rows", [])}
    if "trade_impact" in arts:
        st.session_state["last_trade_impact"] = arts["trade_impact"]
        st.session_state["routed_trade_simulation"] = arts["trade_impact"]
    if "stress_result" in arts:
        st.session_state["last_stress_result"] = arts["stress_result"]
        st.session_state["last_stress_scenario"] = arts.get("stress_scenario")

    if turn.get("context_update"):
        st.session_state["conversation_context"] = dict(turn["context_update"])

    intent_payload = (clarify_override or {}).get("cashflow_intent") or (turn.get("clarification") or {}).get("intent") or {}
    st.session_state["active_inline_workflow"] = {
        "route": route,
        "query": turn.get("query"),
        "intent": intent_payload,
    }
    if route == "TRADE_SIMULATION" and "trade_impact" in arts:
        st.session_state["active_inline_workflow"]["intent"] = {
            "action": arts["trade_impact"].action,
            "ticker": arts["trade_impact"].ticker,
            "amount": arts["trade_impact"].executed_dollars,
        }
    elif route == "STRESS_SIM" and "stress_scenario" in arts:
        sc = arts["stress_scenario"]
        st.session_state["active_inline_workflow"]["intent"] = {
            "target_ticker": sc.target_ticker,
            "dgs10_shift_bps": sc.dgs10_shift_bps,
        }


def _submit_chat_query(
    query: str,
    portfolio,
    clarify_override: Optional[Dict[str, Any]] = None,
    replace_clarification_idx: Optional[int] = None,
) -> None:
    """Run full orchestration with real progress stages and append result into `chat_messages`."""
    prog_bar = st.progress(5, text="Understanding your request...")
    ai_cache = st.session_state.setdefault("ai_call_cache", {})
    st.session_state["ai_in_flight"] = True
    try:
        def _on_stage(pct: int, label: str) -> None:
            prog_bar.progress(min(100, max(0, pct)), text=label)

        turn = run_conversational_turn(
            query=query,
            portfolio=portfolio,
            conversation_context=st.session_state.get("conversation_context"),
            clarify_override=clarify_override,
            progress_callback=_on_stage,
            ai_cache=ai_cache,
            include_ai=True,
        )
    finally:
        st.session_state["ai_in_flight"] = False
        prog_bar.empty()

    msgs = list(st.session_state.get("chat_messages", []))
    entry = {"user_query": query, "turn": turn}
    if replace_clarification_idx is not None and 0 <= replace_clarification_idx < len(msgs):
        msgs[replace_clarification_idx] = entry
    else:
        msgs.append(entry)
    st.session_state["chat_messages"] = msgs

    _sync_shared_artifacts(turn, turn["route"], clarify_override=clarify_override)
    if turn.get("route") == "WITHDRAWAL_SIM" and not turn.get("clarification"):
        # Populate intent fields deterministically on post-clarification run
        imp = (turn.get("raw_artifacts") or {}).get("cashflow_impact")
        if imp is not None:
            st.session_state["active_inline_workflow"]["intent"] = {
                "flow_type": imp.flow_type,
                "amount": imp.requested_amount_usd,
                "funding_method": imp.funding_method,
            }

    st.session_state["ws_clear_input_next_run"] = True


def _render_chart_item(chart_type: str, payload: Any, chart_key: str) -> None:
    if chart_type == "before_after_weights":
        st.plotly_chart(
            chart_before_after_weights(
                payload["pre"],
                payload["post"],
                title=payload.get("title", "Portfolio Weights: Before vs. After Trade"),
            ),
            use_container_width=True,
            key=chart_key,
        )
    elif chart_type == "withdrawal_sensitivity":
        st.plotly_chart(chart_withdrawal_sensitivity(payload), use_container_width=True, key=chart_key)
    elif chart_type == "stress_impacts":
        st.plotly_chart(chart_stress_impacts(payload), use_container_width=True, key=chart_key)
    elif chart_type == "valuation_comparison":
        st.plotly_chart(chart_valuation_comparison(payload), use_container_width=True, key=chart_key)
    elif chart_type == "allocation_donut":
        st.plotly_chart(chart_portfolio_allocation(payload), use_container_width=True, key=chart_key)
    elif chart_type == "weight_vs_risk":
        st.plotly_chart(chart_weight_vs_risk_contribution(payload), use_container_width=True, key=chart_key)
    elif chart_type == "historical_performance":
        st.plotly_chart(chart_historical_performance(payload), use_container_width=True, key=chart_key)


def _render_clarification_controls(turn: Dict[str, Any], msg_idx: int, portfolio) -> None:
    clar = turn["clarification"]
    c_type = clar["type"]
    intent = clar["intent"]
    t_id = turn["turn_id"]

    if c_type == "CASH_FLOW":
        flow_type = intent["flow_type"]
        amt = float(intent.get("amount") or (250_000.0 if flow_type == "WITHDRAWAL" else 100_000.0))
        if flow_type == "WITHDRAWAL":
            b1, b2 = st.columns(2)
            with b1:
                if st.button(
                    f"Proportional liquidation ({fmt_currency(amt, 0)})",
                    type="primary",
                    key=f"clar_prop_{t_id}",
                    use_container_width=True,
                ):
                    ovr = {
                        "route": "WITHDRAWAL_SIM",
                        "cashflow_intent": {
                            "intent_type": "CASH_FLOW_SIM",
                            "flow_type": "WITHDRAWAL",
                            "amount": amt,
                            "funding_method": "PROPORTIONAL",
                            "clarification_needed": False,
                        },
                    }
                    _submit_chat_query(f"{turn['query']} (Proportional liquidation)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                    st.rerun()
            with b2:
                if st.button(
                    f"Cash-first liquidation ({fmt_currency(amt, 0)})",
                    key=f"clar_cf_{t_id}",
                    use_container_width=True,
                ):
                    ovr = {
                        "route": "WITHDRAWAL_SIM",
                        "cashflow_intent": {
                            "intent_type": "CASH_FLOW_SIM",
                            "flow_type": "WITHDRAWAL",
                            "amount": amt,
                            "funding_method": "CASH_FIRST",
                            "clarification_needed": False,
                        },
                    }
                    _submit_chat_query(f"{turn['query']} (Cash-first liquidation)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                    st.rerun()

            with st.expander("Or choose specific holdings & amounts", expanded=False):
                choices = ["CASH"] + [h.ticker for h in portfolio.holdings if h.quantity > 0]
                sel_map: Dict[str, float] = {}
                cols = st.columns(min(4, len(choices)))
                for idx, tk in enumerate(choices):
                    with cols[idx % len(cols)]:
                        def_val = min(amt, 100_000.0) if tk == "CASH" else (amt - min(amt, 100_000.0) if idx == 1 else 0.0)
                        val = st.number_input(f"{tk} ($)", 0.0, amt * 2.0, float(def_val), 5_000.0, key=f"clar_sel_{t_id}_{tk}")
                        if val > 0:
                            sel_map[tk] = float(val)
                tot_s = sum(sel_map.values())
                if abs(tot_s - amt) > 0.05:
                    st.warning(f"Selected amounts sum to {fmt_currency(tot_s, 2)} (target {fmt_currency(amt, 2)}).")
                if st.button("Run Selected Liquidation", key=f"clar_sel_run_{t_id}", disabled=abs(tot_s - amt) > 0.05):
                    ovr = {
                        "route": "WITHDRAWAL_SIM",
                        "cashflow_intent": {
                            "intent_type": "CASH_FLOW_SIM",
                            "flow_type": "WITHDRAWAL",
                            "amount": amt,
                            "funding_method": "SELECTED",
                            "selected_amounts": sel_map,
                            "clarification_needed": False,
                        },
                    }
                    _submit_chat_query(f"{turn['query']} (Selected holdings)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                    st.rerun()
        else:
            b1, b2 = st.columns(2)
            with b1:
                if st.button(f"Retain {fmt_currency(amt, 0)} in Cash", type="primary", key=f"clar_c_cash_{t_id}", use_container_width=True):
                    ovr = {"route": "CONTRIBUTION_SIM", "cashflow_intent": {"intent_type": "CASH_FLOW_SIM", "flow_type": "CONTRIBUTION", "amount": amt, "funding_method": "CASH", "clarification_needed": False}}
                    _submit_chat_query(f"{turn['query']} (Hold in Cash)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                    st.rerun()
            with b2:
                if st.button("Invest Proportionally at Current Weights", key=f"clar_c_prop_{t_id}", use_container_width=True):
                    ovr = {"route": "CONTRIBUTION_SIM", "cashflow_intent": {"intent_type": "CASH_FLOW_SIM", "flow_type": "CONTRIBUTION", "amount": amt, "funding_method": "PROPORTIONAL", "clarification_needed": False}}
                    _submit_chat_query(f"{turn['query']} (Proportional allocation)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                    st.rerun()

    elif c_type == "TRADE":
        act = intent.get("action", "BUY")
        tk = intent.get("ticker", "IREN")
        amt = float(intent.get("amount") or 50_000.0)
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button(f"Use Available Cash", type="primary", key=f"clar_tr_cash_{t_id}", use_container_width=True):
                ovr = {"route": "TRADE_SIMULATION", "trade_intent": {**intent, "funding_source": "CASH", "clarification_needed": False}}
                _submit_chat_query(f"{turn['query']} (Funded from Cash)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                st.rerun()
        with b2:
            if st.button("New Cash Contribution", key=f"clar_tr_new_{t_id}", use_container_width=True):
                ovr = {"route": "TRADE_SIMULATION", "trade_intent": {**intent, "funding_source": "NEW_CONTRIBUTION", "clarification_needed": False}}
                _submit_chat_query(f"{turn['query']} (New Cash Contribution)", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                st.rerun()
        with b3:
            alt_sell = next((h.ticker for h in portfolio.holdings if h.ticker != tk and h.quantity > 0), None)
            if alt_sell and st.button(f"Rotate from {alt_sell}", key=f"clar_tr_rot_{t_id}", use_container_width=True):
                ovr = {"route": "TRADE_SIMULATION", "trade_intent": {**intent, "funding_source": "SELL_HOLDING", "funding_ticker": alt_sell, "clarification_needed": False}}
                _submit_chat_query(f"{turn['query']} (Rotate from {alt_sell})", portfolio, clarify_override=ovr, replace_clarification_idx=msg_idx)
                st.rerun()


def _render_assistant_turn(turn: Dict[str, Any], msg_idx: int, is_latest: bool, portfolio) -> None:
    """Render an assistant turn following the structured 8-section response design."""
    sec = turn["sections"]
    ai_meta = turn["ai_status"]
    mode = ai_meta["mode"]
    t_id = turn["turn_id"]

    if mode == "LIVE_API":
        badge_cls, badge_lbl = "pi-badge-pass", f"LIVE_API • {ai_meta['model']} • VALID"
    elif mode == "CLARIFICATION_GATE":
        badge_cls, badge_lbl = "pi-badge-info", "CLARIFICATION NEEDED"
    elif "DETERMINISTIC" in mode:
        badge_cls, badge_lbl = "pi-badge-muted", "DETERMINISTIC ANALYSIS"
    else:
        badge_cls, badge_lbl = "pi-badge-warn", mode

    cache_tag = " • cached" if ai_meta.get("cached") else ""
    timing = turn.get("timing", {})
    st.markdown(
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;margin-bottom:0.45rem;">'
        f'<span style="font-size:0.76rem;color:#94A3B8;">{html.escape(turn["basis_label"])}</span>'
        f'<span class="pi-badge {badge_cls}">{html.escape(badge_lbl)}{html.escape(cache_tag)} • {timing.get("deterministic_ms", 0):.0f} ms engine / {timing.get("total_sec", 0):.2f}s</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Interactive clarification inside chat if required
    if turn.get("clarification"):
        render_safe_md(f"**Direct Answer:** {sec['direct_answer']}")
        st.caption(sec.get("interpretation", ""))
        _render_clarification_controls(turn, msg_idx, portfolio)
        return

    # A. Direct Answer
    if turn.get("is_simple"):
        render_safe_md(sec["direct_answer"])
    else:
        st.markdown("**A. Direct Answer**")
        render_safe_md(sec["direct_answer"])

    # B. Key Financial Metrics
    if sec.get("kpis"):
        if not turn.get("is_simple"):
            st.markdown("**B. Key Financial Metrics**")
        render_kpi_row(sec["kpis"])
    if sec.get("metrics_rows"):
        st.dataframe(pd.DataFrame(sec["metrics_rows"]), use_container_width=True, hide_index=True)

    # C. Visual Analysis
    charts = sec.get("charts") or []
    if charts:
        if not turn.get("is_simple"):
            st.markdown("**C. Visual Analysis**")
        if len(charts) == 1:
            _render_chart_item(charts[0][0], charts[0][1], f"ch_{t_id}_0")
        else:
            for i in range(0, len(charts), 2):
                cols = st.columns(2 if i + 1 < len(charts) else 1)
                for offset, col in enumerate(cols):
                    if i + offset < len(charts):
                        with col:
                            _render_chart_item(charts[i + offset][0], charts[i + offset][1], f"ch_{t_id}_{i+offset}")

    # D. Interpretation
    if sec.get("interpretation"):
        if not turn.get("is_simple"):
            st.markdown("**D. Interpretation**")
        if turn["route"] == "EXECUTIVE_REPORT":
            with st.expander("Full Executive Report Narrative", expanded=True):
                render_safe_md(sec["interpretation"])
        else:
            render_safe_md(sec["interpretation"])

    # E. Risks and Restrictions (NEVER hidden!)
    risks = sec.get("risks_and_restrictions") or []
    if risks:
        if not turn.get("is_simple"):
            st.markdown("**E. Risks & Investment Restrictions**")
        for rk in risks:
            if "Breach" in rk or "REFUSAL" in rk or "FAIL" in rk:
                st.error(rk)
            elif "Unavailable" in rk or "Concentration" in rk:
                st.warning(rk)
            else:
                st.info(rk)

    # F. Decision Implications & Explicit Confirmation Gate
    impls = sec.get("decision_implications") or []
    if impls and not turn.get("is_simple"):
        st.markdown("**F. Decision Implications**")
        for item in impls:
            render_safe_md(f"- {item}")

    cand = turn.get("apply_candidate")
    if cand is not None:
        sig_match = turn.get("portfolio_signature") == get_active_signature()
        with st.container(border=True):
            st.caption("Active portfolio has NOT been modified. Explicit confirmation is required to apply this hypothetical change.")
            c1, c2 = st.columns([2.2, 1.0])
            with c1:
                ok_chk = st.checkbox(
                    "I explicitly confirm applying this simulated scenario to the active portfolio.",
                    key=f"apply_chk_{t_id}",
                    disabled=not sig_match,
                )
            with c2:
                if st.button(
                    turn.get("apply_label") or "Apply to Active Portfolio",
                    key=f"apply_btn_{t_id}",
                    disabled=(not ok_chk or not sig_match),
                    use_container_width=True,
                ):
                    set_active_portfolio(cand)
                    st.success("Applied change to Active Portfolio. Prior AI analyses are now marked stale relative to the new state.")
                    st.rerun()

    # Downloads for Executive Report turns
    ev = sec.get("evidence") or {}
    if turn["route"] == "EXECUTIVE_REPORT" and ev.get("report_markdown"):
        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button("Download Markdown (.md)", data=ev["report_markdown"].encode("utf-8"), file_name=f"{portfolio.portfolio_id}_report.md", mime="text/markdown", key=f"dl_md_{t_id}")
        with dl2:
            if ev.get("report_pdf"):
                st.download_button("Download PDF (.pdf)", data=ev["report_pdf"], file_name=f"{portfolio.portfolio_id}_report.pdf", mime="application/pdf", key=f"dl_pdf_{t_id}")

    # G. Evidence & Institutional Detail Expander
    with st.expander("G. Evidence, Data Sources, Methodology & Validation", expanded=False):
        st.caption(f"Point-in-time cutoff: {ev.get('cutoff', portfolio.as_of_date)} | Basis: {turn['basis_label']}")
        if "reconciliation_ok" in ev:
            st.write(f"Accounting Reconciliation: {'PASS' if ev['reconciliation_ok'] else 'FAIL'} (error ${ev.get('reconciliation_error_usd', 0.0):.4f})")
        if ev.get("deterministic_explanation"):
            render_safe_md(f"**Deterministic Engine Summary:** {ev['deterministic_explanation']}")
        if ev.get("sensitivity_rows"):
            st.dataframe(pd.DataFrame(ev["sensitivity_rows"]), use_container_width=True, hide_index=True)
        if ev.get("mandate_rules"):
            render_mandate_table({"preset_name": portfolio.constraints.preset_name, "overall_verdict": "Policy Breakdown", "rules": ev["mandate_rules"]})
        if ev.get("external_links"):
            links = ev["external_links"]
            st.caption("External Market Intelligence Links (Excluded from 2026-12-04 PIT calculations):")
            for k, url in links.items():
                st.markdown(f"- [{k.replace('_', ' ').title()}]({url})")
        if ai_meta.get("errors"):
            st.caption(f"AI Diagnostics / Fallback Reason: {'; '.join(ai_meta['errors'])}")
        if turn.get("deep_link"):
            lbl, target_sec = turn["deep_link"]
            if st.button(lbl, key=f"deep_{t_id}"):
                st.session_state["nav_section"] = target_sec
                st.rerun()

    # H. Follow-up Questions (rendered prominently on the latest turn)
    followups = sec.get("followups") or []
    if is_latest and followups:
        st.markdown("**H. Suggested Follow-Ups**")
        f_cols = st.columns(len(followups))
        for f_idx, (col, fq) in enumerate(zip(f_cols, followups)):
            with col:
                if st.button(fq, key=f"fu_{t_id}_{f_idx}", use_container_width=True, disabled=bool(st.session_state.get("ai_in_flight", False))):
                    _submit_chat_query(fq, portfolio)
                    st.rerun()


def render() -> None:
    if st.session_state.pop("ws_clear_input_next_run", False):
        st.session_state["ws_question_box"] = ""

    portfolio = st.session_state["active_portfolio"]
    analytics = cached_analyze_portfolio(portfolio)
    mandate = cached_evaluate_mandate(portfolio, analytics)
    fwd = analytics["modeled_forward"]
    chat_messages = list(st.session_state.get("chat_messages", []))
    is_conversation_state = len(chat_messages) > 0

    # Preserved standalone guided portfolio view when triggered explicitly by legacy/Phase 3 flows
    guided_active = st.session_state.get("guided_portfolio_active", False) or st.session_state.get("guided_portfolio_bundle") is not None

    # ==================================================================
    # STATE A: INITIAL WORKSPACE (NO ACTIVE CONVERSATION)
    # ==================================================================
    if not is_conversation_state and not guided_active:
        top_l, top_r = st.columns([3.0, 1.0])
        with top_l:
            st.markdown(
                """
                <div style="display:flex;align-items:center;gap:0.65rem;margin-bottom:0.15rem;">
                  <div style="width:30px;height:30px;border-radius:7px;background:#0F172A;border:1px solid #4F7CAC;display:flex;align-items:center;justify-content:center;font-weight:700;color:#E2E8F0;font-size:0.85rem;">D</div>
                  <div>
                    <div style="font-size:1.3rem;font-weight:700;color:#E2E8F0;line-height:1.15;">Dumont AI Advisor</div>
                    <div style="font-size:0.82rem;color:#94A3B8;">Portfolio Intelligence AI &mdash; Integrated Corporate Valuation &amp; Portfolio Decision Support</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with top_r:
            ai_cfg = get_ai_config()
            if ai_cfg.get("api_key_configured"):
                st.markdown(
                    f'<div style="text-align:right;margin-top:0.35rem;"><span class="pi-badge pi-badge-pass">Connected &bull; {html.escape(st.session_state.get("selected_ai_model", DEFAULT_MODEL))}</span></div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div style="text-align:right;margin-top:0.35rem;"><span class="pi-badge pi-badge-warn">Offline &bull; Deterministic Mode</span></div>',
                    unsafe_allow_html=True,
                )

        render_kpi_row(
            [
                {"label": "Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": f"{len(analytics['positions'])} holdings + {analytics['cash_weight_pct']:.1f}% cash", "tone": "muted"},
                {"label": "Expected Annual Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": "Net after advisory & ETF fees", "tone": "pass"},
                {"label": "Expected Annual Gain", "value": fmt_currency(fwd["expected_annual_dollar_gain"], 0), "sub": "Forward modeled (not guaranteed)", "tone": "pass"},
                {"label": "Annual Volatility", "value": fmt_pct(fwd["annualized_volatility_pct"]), "sub": f"Sharpe {fwd['forward_sharpe_ratio']:.3f} | Policy: {mandate['overall_verdict']}", "tone": "warn" if not mandate["mandatory_compliant"] else "info"},
            ]
        )

        with st.container(border=True):
            st.markdown(
                '<h2 style="text-align:center;font-size:1.3rem;font-weight:650;color:#F8FAFC;margin:0.15rem 0 0.65rem 0;">What would you like to analyze?</h2>',
                unsafe_allow_html=True,
            )
            p_col, b_col = st.columns([4.2, 0.95])
            with p_col:
                question = st.text_input(
                    "Ask anything about your portfolio...",
                    placeholder="Try: 'What happens if I withdraw $250,000?' or 'Sell $50,000 of Apple' or 'Rates +100 bps'",
                    key="ws_question_box",
                    label_visibility="collapsed",
                )
            with b_col:
                ask_clicked = st.button(
                    "Ask AI ->",
                    type="primary",
                    key="ws_ask_btn",
                    use_container_width=True,
                    disabled=bool(st.session_state.get("ai_in_flight", False)),
                )
            st.caption(f"Active portfolio: {portfolio.portfolio_id} ({portfolio.name})  •  Point-in-time cutoff: {portfolio.as_of_date}")

            if ask_clicked and question.strip():
                _submit_chat_query(question.strip(), portfolio)
                st.rerun()

            st.markdown('<div style="font-size:0.75rem;color:#94A3B8;margin-top:0.2rem;margin-bottom:0.25rem;">Try asking (click to populate prompt):</div>', unsafe_allow_html=True)
            pill_cols = st.columns(len(SAMPLE_PROMPTS))
            for pcol, (short_lbl, full_prompt) in zip(pill_cols, SAMPLE_PROMPTS):
                with pcol:
                    st.button(
                        short_lbl,
                        key=f"ws_pill_{short_lbl}",
                        on_click=_apply_prompt_shortcut,
                        args=(full_prompt,),
                        use_container_width=True,
                        disabled=bool(st.session_state.get("ai_in_flight", False)),
                    )

        st.markdown('<div class="pi-section-label" style="margin-top:0.65rem;">Suggested analyses</div>', unsafe_allow_html=True)
        for row_start in (0, 2, 4):
            cols = st.columns(2)
            for idx in range(row_start, row_start + 2):
                card = SUGGESTED_CARDS[idx]
                with cols[idx % 2]:
                    st.button(
                        f"{card['title']}\n{card['desc']}",
                        key=f"ws_card_{idx}",
                        on_click=_apply_prompt_shortcut,
                        args=(card["prompt"],),
                        use_container_width=True,
                        disabled=bool(st.session_state.get("ai_in_flight", False)),
                    )

        st.caption(f"Financial data cutoff: {portfolio.as_of_date} • FIN 439 Educational & Decision-Support Platform")
        return

    # ==================================================================
    # STATE B: ACTIVE CONVERSATION (OR EXPLICIT LEGACY GUIDED PORTFOLIO)
    # ==================================================================
    bar_l, bar_r = st.columns([3.6, 0.9])
    with bar_l:
        st.markdown(
            f"<div style='display:flex;align-items:center;gap:0.6rem;padding:0.2rem 0 0.5rem 0;'>"
            f"<span style='font-weight:700;color:#E2E8F0;font-size:1.05rem;'>Dumont AI Advisor</span>"
            f"<span style='color:#64748B;'>|</span>"
            f"<span style='color:#94A3B8;font-size:0.85rem;'>Active: {html.escape(portfolio.name)} ({html.escape(fmt_currency(portfolio.total_value, 0))}) &bull; Cutoff {portfolio.as_of_date}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with bar_r:
        st.button(
            "New Chat",
            key="ws_stateb_new_chat",
            on_click=reset_new_ai_session,
            use_container_width=True,
        )

    st.divider()

    # Optional preserved guided checklist view if triggered programmatically
    if guided_active and not is_conversation_state:
        bundle = st.session_state.get("guided_portfolio_bundle")
        cfg = render_guided_configuration_panel("portfolio_analysis", prefix="ws_gp", show_preferences=True)
        if st.button("Generate Analysis", type="primary", key="ws_gp_run_btn"):
            progress_slot = st.empty()
            def _update_prog(steps_state):
                with progress_slot.container():
                    render_progress_status_panel(steps_state)
            new_bundle = execute_portfolio_guided_analysis(
                portfolio=portfolio,
                selected_areas=cfg["selected_areas"],
                preferences=cfg["preferences"],
                progress_callback=_update_prog,
            )
            st.session_state["guided_portfolio_bundle"] = new_bundle
            bundle = new_bundle
        if bundle is not None:
            render_portfolio_briefing(bundle)
        return

    # Render chronological conversation messages
    for idx, item in enumerate(chat_messages):
        with st.chat_message("user"):
            render_safe_md(item["user_query"])
        with st.chat_message("assistant"):
            _render_assistant_turn(item["turn"], idx, is_latest=(idx == len(chat_messages) - 1), portfolio=portfolio)

    # Persistent follow-up composer at the bottom of the conversation
    st.divider()
    f_col, fb_col = st.columns([4.2, 0.95])
    with f_col:
        followup_q = st.text_input(
            "Follow-up question",
            placeholder="Ask a follow-up (e.g. 'What if I withdraw only $100,000 instead?' or 'Compare that with cash-first')",
            key="ws_question_box",
            label_visibility="collapsed",
        )
    with fb_col:
        send_clicked = st.button(
            "Ask AI ->",
            type="primary",
            key="ws_ask_btn",
            use_container_width=True,
            disabled=bool(st.session_state.get("ai_in_flight", False)),
        )

    if send_clicked and followup_q.strip():
        _submit_chat_query(followup_q.strip(), portfolio)
        st.rerun()
