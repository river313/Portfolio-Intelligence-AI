"""
ui/theme.py — Institutional Design System Tokens & Restrained Dark Financial Theme

Palette:
  - Canvas (Midnight Navy): #0B1220
  - Secondary / Sidebar (Graphite): #111827
  - Elevated Card Panels: #1E293B
  - Primary Accent: #3B82F6
  - Primary Text: #F8FAFC
  - Secondary Text: #94A3B8
  - Positive / Negative / Warning: #22C55E / #EF4444 / #F59E0B
"""

from __future__ import annotations

import streamlit as st

COLORS = {
    "bg_canvas": "#0B1220",
    "bg_surface": "#111827",
    "bg_elevated": "#1E293B",
    "border": "rgba(148, 163, 184, 0.16)",
    "accent": "#3B82F6",
    "text_primary": "#F8FAFC",
    "text_secondary": "#94A3B8",
    "positive": "#22C55E",
    "negative": "#EF4444",
    "warning": "#F59E0B",
}


def inject_theme() -> None:
    """Apply consistent institutional dark financial CSS tokens to Streamlit."""
    css = f"""
    <style>
      .stApp {{
        background-color: {COLORS["bg_canvas"]};
        color: {COLORS["text_primary"]};
        font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
      }}
      [data-testid="stSidebar"] {{
        background-color: {COLORS["bg_surface"]};
        border-right: 1px solid {COLORS["border"]};
      }}
      [data-testid="stHeader"] {{
        background-color: rgba(11, 18, 32, 0.85);
      }}
      .pi-page-header {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        padding: 0.25rem 0 1rem 0;
        border-bottom: 1px solid {COLORS["border"]};
        margin-bottom: 1.25rem;
      }}
      .pi-page-title {{
        font-size: 1.55rem;
        font-weight: 600;
        letter-spacing: -0.015em;
        color: {COLORS["text_primary"]};
        margin: 0;
      }}
      .pi-page-subtitle {{
        font-size: 0.9rem;
        color: {COLORS["text_secondary"]};
        margin-top: 0.25rem;
      }}
      .pi-card {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 0.95rem 1.05rem;
        margin-bottom: 0.75rem;
      }}
      .pi-kpi-label {{
        font-size: 0.76rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: {COLORS["text_secondary"]};
        margin-bottom: 0.3rem;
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
        margin-top: 0.3rem;
        color: {COLORS["text_secondary"]};
      }}
      .pi-badge {{
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 4px;
        font-size: 0.74rem;
        font-weight: 600;
        letter-spacing: 0.03em;
        text-transform: uppercase;
      }}
      .pi-badge-pass {{ background: rgba(34, 197, 94, 0.14); color: {COLORS["positive"]}; border: 1px solid rgba(34, 197, 94, 0.35); }}
      .pi-badge-fail {{ background: rgba(239, 68, 68, 0.14); color: {COLORS["negative"]}; border: 1px solid rgba(239, 68, 68, 0.35); }}
      .pi-badge-warn {{ background: rgba(245, 158, 11, 0.14); color: {COLORS["warning"]}; border: 1px solid rgba(245, 158, 11, 0.35); }}
      .pi-badge-info {{ background: rgba(59, 130, 246, 0.14); color: {COLORS["accent"]}; border: 1px solid rgba(59, 130, 246, 0.35); }}
      .pi-badge-muted {{ background: rgba(148, 163, 184, 0.12); color: {COLORS["text_secondary"]}; border: 1px solid {COLORS["border"]}; }}
      .pi-section-label {{
        font-size: 0.8rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: {COLORS["text_secondary"]};
        margin: 0.85rem 0 0.45rem 0;
      }}
      .pi-sidebar-box {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 0.8rem 0.9rem;
        margin-top: 0.5rem;
        font-size: 0.84rem;
      }}
      div[data-testid="stMetric"] {{
        background-color: {COLORS["bg_elevated"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 0.75rem 0.9rem;
      }}
      .stTabs [data-baseweb="tab-list"] {{
        gap: 0.4rem;
        border-bottom: 1px solid {COLORS["border"]};
      }}
      .stTabs [data-baseweb="tab"] {{
        padding: 0.5rem 0.95rem;
        color: {COLORS["text_secondary"]};
      }}
      .stTabs [aria-selected="true"] {{
        color: {COLORS["text_primary"]} !important;
        border-bottom: 2px solid {COLORS["accent"]} !important;
      }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)
