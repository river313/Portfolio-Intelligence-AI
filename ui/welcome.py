"""
ui/welcome.py — Minimalist Full-Screen Welcome Entry for Dumont AI Advisor

Displays once per new browser session (and on explicit Home navigation) with
private-wealth typography, original geometric monogram, academic identification,
and educational decision-support disclaimer.
"""

from __future__ import annotations

import streamlit as st

from core.universe import COMMON_AS_OF_DATE


DUMONT_MONOGRAM_SVG = """
<svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="Dumont AI Advisor Monogram">
  <rect x="2" y="2" width="60" height="60" rx="14" fill="#0F172A" stroke="#4F7CAC" stroke-width="1.5"/>
  <path d="M21 18V46" stroke="#E2E8F0" stroke-width="2.6" stroke-linecap="square"/>
  <path d="M21 18H31C39.2 18 45 24.1 45 32C45 39.9 39.2 46 31 46H21" stroke="#94A3B8" stroke-width="2.4" stroke-linecap="square"/>
  <path d="M27 25V39" stroke="#4F7CAC" stroke-width="2.0" stroke-linecap="square"/>
</svg>
"""


def _enter_workspace() -> None:
    """Transition out of the welcome gate into AI Workspace."""
    st.session_state["show_welcome"] = False
    st.session_state["nav_section"] = "AI Workspace"


def render_welcome() -> None:
    """Render minimalist private-wealth welcome experience hiding analytical sidebar."""
    st.markdown(
        """
        <style>
          [data-testid="stSidebar"] { display: none !important; }
          [data-testid="collapsedControl"] { display: none !important; }
          .dumont-welcome-wrap {
            max-width: 680px;
            margin: 6vh auto 2rem auto;
            padding: 3rem 2.5rem 2.5rem 2.5rem;
            background: linear-gradient(180deg, rgba(15, 23, 42, 0.92) 0%, rgba(11, 18, 32, 0.98) 100%);
            border: 1px solid rgba(148, 163, 184, 0.20);
            border-radius: 16px;
            text-align: center;
          }
          .dumont-brand-title {
            font-size: 2.05rem;
            font-weight: 600;
            letter-spacing: 0.22em;
            color: #E2E8F0;
            margin: 1.25rem 0 0.55rem 0;
          }
          .dumont-slogan {
            font-size: 1.08rem;
            font-weight: 400;
            color: #94A3B8;
            letter-spacing: 0.02em;
            margin-bottom: 1.75rem;
          }
          .dumont-rule {
            width: 56px;
            height: 1px;
            background: #4F7CAC;
            margin: 0 auto 1.5rem auto;
          }
          .dumont-academic-title {
            font-size: 0.84rem;
            font-weight: 500;
            letter-spacing: 0.04em;
            color: #CBD5E1;
            margin-bottom: 0.5rem;
          }
          .dumont-disclaimer {
            font-size: 0.77rem;
            line-height: 1.55;
            color: #64748B;
            max-width: 540px;
            margin: 1.65rem auto 0 auto;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="dumont-welcome-wrap">
          <div style="display:flex;justify-content:center;">{DUMONT_MONOGRAM_SVG}</div>
          <div class="dumont-brand-title">DUMONT AI ADVISOR</div>
          <div class="dumont-slogan">Intelligence behind every investment decision.</div>
          <div class="dumont-rule"></div>
          <div class="dumont-academic-title">Portfolio Intelligence AI &mdash; Integrated Corporate Valuation and Portfolio Decision Support</div>
          <div style="font-size:0.78rem;color:#64748B;">Point-in-Time Financial Cutoff: {COMMON_AS_OF_DATE}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1.4, 1.0, 1.4])
    with center_col:
        st.button(
            "Next  ->",
            type="primary",
            key="welcome_next_btn",
            on_click=_enter_workspace,
            use_container_width=True,
        )

    st.markdown(
        """
        <div class="dumont-disclaimer">
          FIN 43900 Capstone &bull; Purdue University (Educational Decision-Support Demonstration).<br/>
          Dumont AI Advisor is not a licensed investment adviser, does not provide personalized investment advice,
          and never executes real brokerage or securities transactions.
        </div>
        """,
        unsafe_allow_html=True,
    )
