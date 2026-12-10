"""
ui/state.py — Shared Session State Management, 5+2 Navigation, Guided Flow & Stale Detection
"""

from __future__ import annotations

import streamlit as st

from ai.context_builder import compute_portfolio_signature
from core.mandate_engine import get_mandate_presets
from core.models import Portfolio
from core.portfolio_engine import build_portfolio_from_target_weights
from core.universe import COMMON_AS_OF_DATE

PRIMARY_NAV_SECTIONS = [
    "AI Workspace",
    "My Portfolio",
    "Investment Research",
    "Decision Lab",
    "Reports",
]

SECONDARY_NAV_SECTIONS = [
    "Methodology & Validation",
    "Settings",
]

NAV_SECTIONS = PRIMARY_NAV_SECTIONS + SECONDARY_NAV_SECTIONS

DEFAULT_DEMO_WEIGHTS = {
    "SPY": 0.50,
    "IEF": 0.25,
    "AAPL": 0.10,
    "IREN": 0.05,
    "CASH": 0.10,
}


def build_default_demo_portfolio() -> Portfolio:
    """Construct the clean baseline balanced portfolio using deterministic universe pricing."""
    presets = get_mandate_presets()
    return build_portfolio_from_target_weights(
        portfolio_id="PI-DEMO-01",
        name="Balanced Institutional Portfolio",
        total_capital_usd=1_000_000.0,
        target_weights=DEFAULT_DEMO_WEIGHTS,
        constraints=presets["Custom Balanced Portfolio"],
        as_of_date=COMMON_AS_OF_DATE,
    )


def ensure_session_state() -> None:
    """Initialize shared portfolio, welcome gate, conversation context, simulation, and cache state."""
    if "show_welcome" not in st.session_state:
        st.session_state["show_welcome"] = True
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []
    if "conversation_context" not in st.session_state:
        st.session_state["conversation_context"] = {}
    if "pending_clarification" not in st.session_state:
        st.session_state["pending_clarification"] = None
    if "active_portfolio" not in st.session_state:
        st.session_state["active_portfolio"] = build_default_demo_portfolio()
    if "last_trade_impact" not in st.session_state:
        st.session_state["last_trade_impact"] = None
    if "last_cashflow_impact" not in st.session_state:
        st.session_state["last_cashflow_impact"] = None
    if "last_withdrawal_sens" not in st.session_state:
        st.session_state["last_withdrawal_sens"] = None
    if "active_inline_workflow" not in st.session_state:
        st.session_state["active_inline_workflow"] = None
    if "last_stress_scenario" not in st.session_state:
        st.session_state["last_stress_scenario"] = None
    if "last_stress_result" not in st.session_state:
        st.session_state["last_stress_result"] = None
    if "ai_results" not in st.session_state:
        st.session_state["ai_results"] = {}
    if "ai_in_flight" not in st.session_state:
        st.session_state["ai_in_flight"] = False
    if "assistant_history" not in st.session_state:
        st.session_state["assistant_history"] = []
    if "nav_section" not in st.session_state or st.session_state["nav_section"] not in NAV_SECTIONS:
        st.session_state["nav_section"] = PRIMARY_NAV_SECTIONS[0]
    if "decision_lab_workflow" not in st.session_state:
        st.session_state["decision_lab_workflow"] = "Simulate a trade"
    if "pending_workflow_intent" not in st.session_state:
        st.session_state["pending_workflow_intent"] = None
    if "routed_trade_simulation" not in st.session_state:
        st.session_state["routed_trade_simulation"] = None
    if "ai_explanation_mode" not in st.session_state:
        st.session_state["ai_explanation_mode"] = "Both (Plain-English & Institutional)"
    if "guided_portfolio_active" not in st.session_state:
        st.session_state["guided_portfolio_active"] = False
    if "guided_portfolio_bundle" not in st.session_state:
        st.session_state["guided_portfolio_bundle"] = None
    if "guided_scroll_to_results" not in st.session_state:
        st.session_state["guided_scroll_to_results"] = False
    if "guided_exec_statuses" not in st.session_state:
        st.session_state["guided_exec_statuses"] = {}


def set_active_portfolio(new_portfolio: Portfolio, preserve_ai: bool = False) -> None:
    """
    Update the active portfolio and clear dependent simulated trade / stress state.
    Previously generated AI results and guided bundles keep their old portfolio_signature
    so explicit STALE warnings trigger automatically.
    """
    st.session_state["active_portfolio"] = new_portfolio
    st.session_state["last_trade_impact"] = None
    st.session_state["last_cashflow_impact"] = None
    st.session_state["last_withdrawal_sens"] = None
    st.session_state["active_inline_workflow"] = None
    st.session_state["last_stress_scenario"] = None
    st.session_state["last_stress_result"] = None
    st.session_state["pending_workflow_intent"] = None
    st.session_state["routed_trade_simulation"] = None


def reset_new_ai_session() -> None:
    """Clear conversation context and open initial AI Workspace without mutating active_portfolio."""
    st.session_state["show_welcome"] = False
    st.session_state["nav_section"] = "AI Workspace"
    st.session_state["ws_question_box"] = ""
    st.session_state["chat_messages"] = []
    st.session_state["conversation_context"] = {}
    st.session_state["pending_clarification"] = None
    st.session_state["pending_workflow_intent"] = None
    st.session_state["routed_trade_simulation"] = None
    st.session_state["active_inline_workflow"] = None
    st.session_state["last_cashflow_impact"] = None
    st.session_state["last_withdrawal_sens"] = None
    st.session_state["guided_portfolio_active"] = False
    st.session_state["guided_scroll_to_results"] = False
    st.session_state["ai_in_flight"] = False


def get_active_signature() -> str:
    return compute_portfolio_signature(st.session_state["active_portfolio"])


def get_slot_staleness(slot_key: str) -> bool:
    """Return True if a stored AI result no longer matches the active portfolio signature."""
    res = st.session_state.get("ai_results", {}).get(slot_key)
    if not res:
        return False
    return res.get("portfolio_signature") != get_active_signature()


def is_guided_bundle_stale(bundle: dict | None) -> bool:
    """Return True if a stored guided briefing bundle reflects an outdated portfolio signature."""
    if not bundle:
        return False
    return bundle.get("portfolio_signature") != get_active_signature()
