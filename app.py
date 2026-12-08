"""
app.py — Portfolio Intelligence AI (Production Investment Intelligence Application)

Run locally:
  streamlit run app.py --server.port 8501

Technical verification dashboard (`dev_dashboard.py`) remains preserved separately
for audit reproducibility.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from ai.client import get_ai_config, get_rate_limit_status
from ui.formatting import fmt_currency
from ui.pages import (
    assistant,
    executive_report,
    overview,
    portfolio,
    research,
    risk_center,
    trade_simulator,
    transparency,
)
from ui.state import NAV_SECTIONS, ensure_session_state
from ui.theme import COLORS, inject_theme

PAGE_DISPATCH = {
    "Overview": overview.render,
    "My Portfolio": portfolio.render,
    "Investment Research": research.render,
    "Trade Simulator": trade_simulator.render,
    "Risk Center": risk_center.render,
    "AI Assistant": assistant.render,
    "Executive Report": executive_report.render,
    "Transparency Center": transparency.render,
}


def render_sidebar() -> str:
    """Render institutional navigation, active portfolio summary, and AI connectivity status."""
    active_p = st.session_state["active_portfolio"]
    ai_cfg = get_ai_config()
    rate = get_rate_limit_status()

    with st.sidebar:
        st.markdown(
            f"""
            <div style="padding:0.2rem 0 0.75rem 0;border-bottom:1px solid {COLORS['border']};">
              <div style="font-size:1.12rem;font-weight:700;color:{COLORS['text_primary']};letter-spacing:-0.01em;">
                Portfolio Intelligence AI
              </div>
              <div style="font-size:0.78rem;color:{COLORS['text_secondary']};margin-top:0.15rem;">
                Financial intelligence. Informed decisions.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="pi-section-label">Workspace</div>', unsafe_allow_html=True)
        selected = st.radio(
            "Navigation",
            options=NAV_SECTIONS,
            index=NAV_SECTIONS.index(st.session_state.get("nav_section", NAV_SECTIONS[0])),
            label_visibility="collapsed",
            key="nav_radio",
        )
        st.session_state["nav_section"] = selected

        st.markdown(
            f"""
            <div class="pi-sidebar-box">
              <div class="pi-kpi-label">Active Portfolio</div>
              <div style="font-weight:600;color:{COLORS['text_primary']};">{html.escape(active_p.name)}</div>
              <div style="color:{COLORS['text_secondary']};font-size:0.82rem;margin-top:0.2rem;">
                Value: <b style="color:{COLORS['text_primary']};">{html.escape(fmt_currency(active_p.total_value, 0))}</b><br/>
                Mandate: {html.escape(active_p.constraints.preset_name)}<br/>
                Cutoff: {html.escape(active_p.as_of_date)}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        key_status = "Configured" if ai_cfg.get("api_key_configured") else "Manual Fallback"
        key_color = COLORS["positive"] if ai_cfg.get("api_key_configured") else COLORS["warning"]
        st.markdown(
            f"""
            <div class="pi-sidebar-box">
              <div class="pi-kpi-label">AI Engine Status</div>
              <div style="font-size:0.82rem;color:{COLORS['text_secondary']};">
                Status: <b style="color:{key_color};">{html.escape(key_status)}</b><br/>
                Model: {html.escape(str(ai_cfg.get('model', 'N/A')))}<br/>
                Quota Remaining: {rate['remaining_last_60s']}/{rate['limit_per_min']} rpm
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    return selected


def main() -> None:
    st.set_page_config(
        page_title="Portfolio Intelligence AI",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_theme()
    ensure_session_state()

    section = render_sidebar()
    handler = PAGE_DISPATCH.get(section, overview.render)
    handler()


if __name__ == "__main__":
    main()
