"""
ui/theme.py — Institutional Design System Tokens & Dark Productivity Styling

Paired with `.streamlit/config.toml` (`base = "dark"`, `primaryColor = "#3B82F6"`)
so Streamlit widgets, tables, inputs, dropdowns, tabs, and buttons share one
coherent Midnight Navy / Graphite dark palette without white-on-white or
red-button defects.
"""

from __future__ import annotations

import streamlit as st

COLORS = {
    "bg_canvas": "#0B1220",
    "bg_surface": "#111827",
    "bg_elevated": "#1E293B",
    "bg_elevated_hover": "#263348",
    "border": "rgba(148, 163, 184, 0.18)",
    "border_strong": "rgba(148, 163, 184, 0.30)",
    "accent": "#4F7CAC",
    "accent_hover": "#3B82F6",
    "text_primary": "#F8FAFC",
    "text_secondary": "#94A3B8",
    "text_muted": "#CBD5E1",
    "positive": "#22C55E",
    "negative": "#EF4444",
    "warning": "#F59E0B",
}


def inject_theme() -> None:
    """Apply consistent institutional dark financial CSS tokens on top of native dark theme."""
    css = f"""
    <style>
      /* Canvas & Typography */
      .stApp, [data-testid="stAppViewContainer"] {{
        background-color: {COLORS["bg_canvas"]};
        color: {COLORS["text_primary"]};
        font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
      }}
      [data-testid="stHeader"] {{
        background-color: rgba(11, 18, 32, 0.90);
        border-bottom: 1px solid {COLORS["border"]};
      }}
      [data-testid="stSidebar"] {{
        background-color: {COLORS["bg_surface"]};
        border-right: 1px solid {COLORS["border"]};
      }}
      [data-testid="stSidebar"] * {{
        color: {COLORS["text_primary"]};
      }}

      /* Global widget labels & captions */
      label, [data-testid="stWidgetLabel"] p, .stCaption, [data-testid="stCaptionContainer"] {{
        color: {COLORS["text_muted"]} !important;
      }}

      /* Inputs, TextAreas, Selectboxes, NumberInputs */
      input, textarea, [data-baseweb="input"] input, [data-baseweb="textarea"] textarea {{
        background-color: {COLORS["bg_elevated"]} !important;
        color: {COLORS["text_primary"]} !important;
        border-color: {COLORS["border_strong"]} !important;
      }}
      [data-baseweb="select"] > div {{
        background-color: {COLORS["bg_elevated"]} !important;
        color: {COLORS["text_primary"]} !important;
        border-color: {COLORS["border_strong"]} !important;
      }}

      /* Buttons: Electric Blue primary, Crisp Slate secondary */
      button[kind="primary"], [data-testid="stBaseButton-primary"] {{
        background-color: {COLORS["accent"]} !important;
        border: 1px solid {COLORS["accent"]} !important;
        color: #FFFFFF !important;
        font-weight: 600 !important;
        border-radius: 8px !important;
      }}
      button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {{
        background-color: {COLORS["accent_hover"]} !important;
        border-color: {COLORS["accent_hover"]} !important;
        color: #FFFFFF !important;
      }}
      button[kind="secondary"], [data-testid="stBaseButton-secondary"],
      [data-testid="stFormSubmitButton"] button {{
        background-color: {COLORS["bg_elevated"]} !important;
        border: 1px solid {COLORS["border_strong"]} !important;
        color: {COLORS["text_primary"]} !important;
        font-weight: 500 !important;
        border-radius: 8px !important;
      }}
      button[kind="secondary"]:hover, [data-testid="stBaseButton-secondary"]:hover,
      [data-testid="stFormSubmitButton"] button:hover {{
        background-color: {COLORS["bg_elevated_hover"]} !important;
        border-color: {COLORS["accent"]} !important;
        color: {COLORS["text_primary"]} !important;
      }}

      /* Sidebar navigation items */
      [data-testid="stSidebar"] button[kind="secondary"] {{
        background-color: transparent !important;
        border: 1px solid transparent !important;
        color: {COLORS["text_muted"]} !important;
        justify-content: flex-start !important;
        text-align: left !important;
        padding: 0.45rem 0.75rem !important;
      }}
      [data-testid="stSidebar"] button[kind="secondary"]:hover {{
        background-color: rgba(30, 41, 59, 0.75) !important;
        border-color: {COLORS["border"]} !important;
        color: {COLORS["text_primary"]} !important;
      }}
      .pi-nav-active {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid rgba(59, 130, 246, 0.40);
        border-left: 3px solid {COLORS["accent"]};
        border-radius: 8px;
        padding: 0.48rem 0.75rem;
        margin-bottom: 0.25rem;
        color: {COLORS["text_primary"]};
        font-weight: 600;
        font-size: 0.9rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }}
      .pi-nav-dot {{
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background-color: {COLORS["accent"]};
        display: inline-block;
      }}

      /* Tabs */
      .stTabs [data-baseweb="tab-list"] {{
        gap: 0.5rem;
        border-bottom: 1px solid {COLORS["border"]};
      }}
      .stTabs [data-baseweb="tab"] {{
        padding: 0.55rem 0.95rem;
        color: {COLORS["text_secondary"]} !important;
        background-color: transparent !important;
      }}
      .stTabs [data-baseweb="tab"]:hover {{
        color: {COLORS["text_primary"]} !important;
      }}
      .stTabs [aria-selected="true"] {{
        color: {COLORS["text_primary"]} !important;
        border-bottom: 2px solid {COLORS["accent"]} !important;
        font-weight: 600 !important;
      }}

      /* DataFrames, Tables & Expanders */
      [data-testid="stDataFrame"], [data-testid="stTable"], [data-testid="stDataEditor"] {{
        background-color: {COLORS["bg_surface"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
      }}
      [data-testid="stExpander"] {{
        background-color: {COLORS["bg_surface"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
      }}

      /* Institutional Cards & Headers */
      .pi-page-header {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        padding: 0.2rem 0 0.9rem 0;
        border-bottom: 1px solid {COLORS["border"]};
        margin-bottom: 1.15rem;
      }}
      .pi-eyebrow {{
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: {COLORS["text_secondary"]};
        margin-bottom: 0.2rem;
      }}
      .pi-page-title {{
        font-size: 1.48rem;
        font-weight: 600;
        letter-spacing: -0.015em;
        color: {COLORS["text_primary"]};
        margin: 0;
      }}
      .pi-page-subtitle {{
        font-size: 0.88rem;
        color: {COLORS["text_secondary"]};
        margin-top: 0.22rem;
      }}
      .pi-card {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 10px;
        padding: 0.9rem 1.05rem;
        margin-bottom: 0.75rem;
      }}
      .pi-kpi-label {{
        font-size: 0.74rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: {COLORS["text_secondary"]};
        margin-bottom: 0.25rem;
      }}
      .pi-kpi-value {{
        font-size: 1.38rem;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        color: {COLORS["text_primary"]};
        line-height: 1.2;
      }}
      .pi-kpi-sub {{
        font-size: 0.78rem;
        font-variant-numeric: tabular-nums;
        margin-top: 0.28rem;
        color: {COLORS["text_secondary"]};
      }}
      .pi-badge {{
        display: inline-block;
        padding: 0.16rem 0.52rem;
        border-radius: 5px;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.03em;
        text-transform: uppercase;
      }}
      .pi-badge-pass {{ background: rgba(34, 197, 94, 0.14); color: {COLORS["positive"]}; border: 1px solid rgba(34, 197, 94, 0.35); }}
      .pi-badge-fail {{ background: rgba(239, 68, 68, 0.14); color: {COLORS["negative"]}; border: 1px solid rgba(239, 68, 68, 0.35); }}
      .pi-badge-warn {{ background: rgba(245, 158, 11, 0.14); color: {COLORS["warning"]}; border: 1px solid rgba(245, 158, 11, 0.35); }}
      .pi-badge-info {{ background: rgba(59, 130, 246, 0.14); color: {COLORS["accent"]}; border: 1px solid rgba(59, 130, 246, 0.35); }}
      .pi-badge-muted {{ background: rgba(148, 163, 184, 0.12); color: {COLORS["text_muted"]}; border: 1px solid {COLORS["border"]}; }}
      .pi-section-label {{
        font-size: 0.74rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: {COLORS["text_secondary"]};
        margin: 0.8rem 0 0.4rem 0;
      }}
      .pi-sidebar-box {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 10px;
        padding: 0.8rem 0.9rem;
        margin-top: 0.55rem;
        font-size: 0.83rem;
      }}
      .pi-msg-user {{
        background-color: rgba(59, 130, 246, 0.12);
        border: 1px solid rgba(59, 130, 246, 0.32);
        border-radius: 10px;
        padding: 0.75rem 1rem;
        margin-bottom: 0.55rem;
        color: {COLORS["text_primary"]};
      }}
      .pi-msg-ai {{
        background-color: {COLORS["bg_surface"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 10px;
        padding: 0.95rem 1.1rem;
        margin-bottom: 0.9rem;
      }}
      .pi-alert-row {{
        background-color: {COLORS["bg_surface"]};
        border: 1px solid {COLORS["border"]};
        border-left: 3px solid {COLORS["warning"]};
        border-radius: 8px;
        padding: 0.7rem 0.95rem;
        margin-bottom: 0.5rem;
      }}
      .pi-alert-row-fail {{
        border-left-color: {COLORS["negative"]};
      }}
      div[data-testid="stMetric"] {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 0.75rem 0.9rem;
      }}
      [data-testid="stChatMessage"] {{
        background-color: {COLORS["bg_surface"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 12px;
        padding: 0.85rem 1.05rem;
        margin-bottom: 0.75rem;
      }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)
