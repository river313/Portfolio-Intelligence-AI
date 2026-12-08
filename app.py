"""
app.py — Portfolio Intelligence AI (AI-First Investment Intelligence Application)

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

from ai.client import get_ai_config
from core.portfolio_engine import analyze_portfolio
from ui.formatting import fmt_currency, fmt_pct
from ui.pages import (
    ai_workspace,
    decision_lab,
    methodology,
    portfolio,
    reports,
    research,
    settings,
)
from ui.state import (
    PRIMARY_NAV_SECTIONS,
    SECONDARY_NAV_SECTIONS,
    ensure_session_state,
    reset_new_ai_session,
)
from ui.theme import COLORS, inject_theme

PAGE_DISPATCH = {
    "AI Workspace": ai_workspace.render,
    "My Portfolio": portfolio.render,
    "Investment Research": research.render,
    "Decision Lab": decision_lab.render,
    "Reports": reports.render,
    "Methodology & Validation": methodology.render,
    "Settings": settings.render,
}

NAV_ICONS = {
    "AI Workspace": ":material/auto_awesome:",
    "My Portfolio": ":material/account_balance_wallet:",
    "Investment Research": ":material/search:",
    "Decision Lab": ":material/science:",
    "Reports": ":material/description:",
    "Methodology & Validation": ":material/verified_user:",
    "Settings": ":material/settings:",
}


def _render_nav_group(items: list[str], active_section: str) -> None:
    for item in items:
        icon = NAV_ICONS.get(item)
        if item == active_section:
            st.markdown(
                f'<div class="pi-nav-active"><span>{html.escape(item)}</span><span class="pi-nav-dot"></span></div>',
                unsafe_allow_html=True,
            )
        else:
            if st.button(item, icon=icon, key=f"nav_btn_{item}", use_container_width=True):
                st.session_state["nav_section"] = item
                st.rerun()


def render_sidebar() -> str:
    """Render modern desktop AI productivity sidebar with 5 primary + 2 secondary sections."""
    active_p = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(active_p)
    ai_cfg = get_ai_config()
    active_sec = st.session_state.get("nav_section", PRIMARY_NAV_SECTIONS[0])

    with st.sidebar:
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:0.65rem;padding:0.15rem 0 0.85rem 0;">
              <div style="width:32px;height:32px;border-radius:8px;background:{COLORS['accent']};display:flex;align-items:center;justify-content:center;font-weight:700;color:#FFFFFF;font-size:0.9rem;">PI</div>
              <div>
                <div style="font-size:1.0rem;font-weight:700;color:{COLORS['text_primary']};line-height:1.1;">Intelligence</div>
                <div style="font-size:0.70rem;letter-spacing:0.08em;text-transform:uppercase;color:{COLORS['text_secondary']};">Portfolio AI</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.button("New AI Analysis", icon=":material/add:", type="primary", key="nav_new_analysis", use_container_width=True):
            reset_new_ai_session()
            st.rerun()

        st.markdown('<div class="pi-section-label">Workspace</div>', unsafe_allow_html=True)
        _render_nav_group(PRIMARY_NAV_SECTIONS, active_sec)

        net_ret = analytics["modeled_forward"]["net_expected_return_pct"]
        st.markdown(
            f"""
            <div class="pi-sidebar-box">
              <div class="pi-kpi-label">Active Portfolio</div>
              <div style="color:{COLORS['text_muted']};font-size:0.84rem;">{html.escape(active_p.name)}</div>
              <div style="font-size:1.22rem;font-weight:700;color:{COLORS['text_primary']};margin:0.15rem 0;font-variant-numeric:tabular-nums;">
                {html.escape(fmt_currency(active_p.total_value, 0))}
              </div>
              <div style="font-size:0.80rem;color:{COLORS['positive']};font-variant-numeric:tabular-nums;">
                {html.escape(fmt_pct(net_ret))} modeled annual return
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        connected = bool(ai_cfg.get("api_key_configured"))
        dot_color = COLORS["positive"] if connected else COLORS["warning"]
        conn_text = "AI engine connected" if connected else "Manual protocol mode"
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:0.45rem;padding:0.55rem 0.2rem 0.35rem 0.2rem;font-size:0.80rem;color:{COLORS['text_muted']};">
              <span style="width:8px;height:8px;border-radius:50%;background:{dot_color};display:inline-block;"></span>
              <span>{html.escape(conn_text)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.divider()
        _render_nav_group(SECONDARY_NAV_SECTIONS, active_sec)

    return st.session_state.get("nav_section", PRIMARY_NAV_SECTIONS[0])


def main() -> None:
    st.set_page_config(
        page_title="Portfolio Intelligence AI",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_theme()
    ensure_session_state()

    section = render_sidebar()
    handler = PAGE_DISPATCH.get(section, ai_workspace.render)
    handler()


if __name__ == "__main__":
    main()
