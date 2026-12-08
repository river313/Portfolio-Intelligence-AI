"""
ui/state.py — Shared Session State Management & Stale AI Detection
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from ai.context_builder import compute_portfolio_signature
from core.mandate_engine import get_mandate_presets
from core.models import Portfolio
from core.portfolio_engine import build_portfolio_from_target_weights
from core.universe import COMMON_AS_OF_DATE

NAV_SECTIONS = [
    "Overview",
    "My Portfolio",
    "Investment Research",
    "Trade Simulator",
    "Risk Center",
    "AI Assistant",
    "Executive Report",
    "Transparency Center",
]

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
    """Initialize shared portfolio, simulation, stress, AI cache, and request locks."""
    if "active_portfolio" not in st.session_state:
        st.session_state["active_portfolio"] = build_default_demo_portfolio()
    if "last_trade_impact" not in st.session_state:
        st.session_state["last_trade_impact"] = None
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
    if "nav_section" not in st.session_state:
        st.session_state["nav_section"] = NAV_SECTIONS[0]


def set_active_portfolio(new_portfolio: Portfolio, preserve_ai: bool = False) -> None:
    """
    Update the active portfolio and clear dependent simulated trade / stress state.
    Previously generated AI results are kept with their old portfolio_signature so stale
    indicators automatically trigger (unless preserve_ai=False leaves signature comparison intact).
    """
    st.session_state["active_portfolio"] = new_portfolio
    st.session_state["last_trade_impact"] = None
    st.session_state["last_stress_scenario"] = None
    st.session_state["last_stress_result"] = None
    if not preserve_ai:
        # Leave existing ai_results entries in place so UI displays explicit STALE badges;
        # new requests overwrite per slot.
        pass


def get_active_signature() -> str:
    return compute_portfolio_signature(st.session_state["active_portfolio"])


def get_slot_staleness(slot_key: str) -> bool:
    """Return True if a stored AI result no longer matches the active portfolio signature."""
    res = st.session_state.get("ai_results", {}).get(slot_key)
    if not res:
        return False
    return res.get("portfolio_signature") != get_active_signature()
