"""
ui/components.py — Reusable Institutional UI Components & Guarded AI Panels

Security & Accuracy Hygiene:
  - All dynamic custom HTML strings are passed through `html.escape(...)`.
  - AI prose and narrative Markdown are rendered natively via `st.markdown(...)`
    with default escaping (never `unsafe_allow_html=True` on AI text).
  - Status badges expose exact route (`LIVE_API`, `MANUAL_PROTOCOL`, `TEST_MOCK`),
    validation state (`VALID`, `INVALID`, `UNAVAILABLE`), and stale status cleanly.
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from ui.formatting import escape_markdown_dollars
from ui.theme import COLORS


def render_safe_md(text: Optional[str]) -> None:
    """Render Markdown safely with escaped literal currency '$' so KaTeX never triggers."""
    st.markdown(escape_markdown_dollars(text))


def render_eyebrow_header(eyebrow: str, title: str, subtitle: str, badges: Optional[List[tuple[str, str]]] = None) -> None:
    """Render clean desktop-style workspace header with optional right-aligned status pills."""
    badge_html = ""
    if badges:
        pills = []
        for text, tone in badges:
            cls = {
                "pass": "pi-badge-pass",
                "fail": "pi-badge-fail",
                "warn": "pi-badge-warn",
                "info": "pi-badge-info",
            }.get(tone, "pi-badge-muted")
            pills.append(f'<span class="pi-badge {cls}">{html.escape(str(text))}</span>')
        badge_html = '<div style="display:flex;gap:0.45rem;flex-wrap:wrap;justify-content:flex-end;">' + "".join(pills) + "</div>"

    st.markdown(
        f"""
        <div class="pi-page-header">
          <div>
            <div class="pi-eyebrow">{html.escape(eyebrow)}</div>
            <h1 class="pi-page-title">{html.escape(title)}</h1>
            <div class="pi-page-subtitle">{html.escape(subtitle)}</div>
          </div>
          {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str, badges: Optional[List[tuple[str, str]]] = None) -> None:
    """Render an institutional top banner with optional right-aligned status pills."""
    badge_html = ""
    if badges:
        pills = []
        for text, tone in badges:
            cls = {
                "pass": "pi-badge-pass",
                "fail": "pi-badge-fail",
                "warn": "pi-badge-warn",
                "info": "pi-badge-info",
            }.get(tone, "pi-badge-muted")
            pills.append(f'<span class="pi-badge {cls}">{html.escape(str(text))}</span>')
        badge_html = '<div style="display:flex;gap:0.45rem;flex-wrap:wrap;justify-content:flex-end;">' + "".join(pills) + "</div>"

    st.markdown(
        f"""
        <div class="pi-page-header">
          <div>
            <h1 class="pi-page-title">{html.escape(title)}</h1>
            <div class="pi-page-subtitle">{html.escape(subtitle)}</div>
          </div>
          {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_badge(label: str, tone: str = "muted") -> str:
    cls = {
        "pass": "pi-badge-pass",
        "fail": "pi-badge-fail",
        "warn": "pi-badge-warn",
        "info": "pi-badge-info",
    }.get(tone, "pi-badge-muted")
    return f'<span class="pi-badge {cls}">{html.escape(str(label))}</span>'


def render_kpi_row(cards: List[Dict[str, str]]) -> None:
    """Render up to 4 institutional KPI cards in an equal-width row."""
    if not cards:
        return
    cols = st.columns(len(cards))
    for col, card in zip(cols, cards):
        tone_color = {
            "pass": COLORS["positive"],
            "fail": COLORS["negative"],
            "warn": COLORS["warning"],
            "info": COLORS["accent"],
        }.get(card.get("tone", "muted"), COLORS["text_secondary"])

        sub_html = f'<div class="pi-kpi-sub" style="color:{tone_color};">{html.escape(card.get("sub", ""))}</div>' if card.get("sub") else ""
        col.markdown(
            f"""
            <div class="pi-card">
              <div class="pi-kpi-label">{html.escape(card.get("label", ""))}</div>
              <div class="pi-kpi-value">{html.escape(card.get("value", "Unavailable"))}</div>
              {sub_html}
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_empty_state(title: str, guidance: str) -> None:
    """Clean institutional empty-state callout guiding the user on next action."""
    st.markdown(
        f"""
        <div class="pi-card" style="border-style:dashed;">
          <div style="font-weight:600;color:{COLORS["text_primary"]};margin-bottom:0.25rem;">{html.escape(title)}</div>
          <div style="color:{COLORS["text_secondary"]};font-size:0.9rem;">{html.escape(guidance)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_refusal_panel(title: str, reason: str, detail: str = "") -> None:
    """Prominent explicit refusal card when DCF eligibility or mandate checks block estimation."""
    det_html = f'<div style="color:{COLORS["text_secondary"]};font-size:0.86rem;margin-top:0.35rem;">{html.escape(detail)}</div>' if detail else ""
    st.markdown(
        f"""
        <div class="pi-card" style="border-color:rgba(239,68,68,0.45);background:rgba(239,68,68,0.08);">
          <div style="display:flex;align-items:center;gap:0.5rem;margin-bottom:0.3rem;">
            <span class="pi-badge pi-badge-fail">ENGINE REFUSAL</span>
            <span style="font-weight:600;color:{COLORS["text_primary"]};">{html.escape(title)}</span>
          </div>
          <div style="color:{COLORS["text_primary"]};font-size:0.92rem;">{html.escape(reason)}</div>
          {det_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_mandate_table(mandate: Dict[str, Any]) -> None:
    """Display configurable mandate compliance rules cleanly separated by status."""
    verdict = str(mandate.get("overall_verdict", "UNAVAILABLE"))
    tone = "pass" if verdict == "COMPLIANT" else ("fail" if "NON-COMPLIANT" in verdict else "warn")
    st.markdown(
        f"""
        <div class="pi-card" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
          <div>
            <span style="font-size:0.78rem;text-transform:uppercase;letter-spacing:0.05em;color:{COLORS["text_secondary"]};">Active Policy Preset</span><br/>
            <span style="font-weight:600;color:{COLORS["text_primary"]};font-size:1rem;">{html.escape(str(mandate.get("preset_name", "Custom")))}</span>
          </div>
          {render_status_badge(verdict, tone)}
        </div>
        """,
        unsafe_allow_html=True,
    )
    rules = mandate.get("rules", [])
    cat_map = {
        "MANDATORY": "Mandatory Restriction",
        "OBJECTIVE_PREFERENCE": "Objective / Alert",
        "LOOKTHROUGH_AUDIT": "Look-Through Audit",
    }
    if rules:
        df = pd.DataFrame(
            [
                {
                    "Rule": r.get("name"),
                    "Category": cat_map.get(str(r.get("category", "")), str(r.get("category", ""))),
                    "Status": r.get("status"),
                    "Actual Value": r.get("actual") if r.get("actual") is not None else "Unavailable",
                    "Required Threshold": r.get("limit") if r.get("limit") is not None else "N/A",
                    "Explanation": r.get("detail"),
                }
                for r in rules
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)


def render_before_after_comparison(rows: List[Dict[str, str]], title: str = "Pre-Trade vs. Post-Trade Impact") -> None:
    """Clean tabular comparison of key portfolio metrics before and after an action."""
    st.markdown(f'<div class="pi-section-label">{html.escape(title)}</div>', unsafe_allow_html=True)
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)


def render_ai_status_header(result: Dict[str, Any], is_stale: bool = False) -> None:
    """Render honest execution route, validation status, model ID, latency, and stale indicator."""
    env = result.get("envelope")
    val = result.get("validation")
    exec_mode = getattr(env, "response_mode", "UNKNOWN") if env else "UNKNOWN"
    model_used = getattr(env, "model", "unknown") if env else "unknown"
    latency = getattr(env, "latency_sec", None) if env else None
    val_status = getattr(val, "status", "UNKNOWN") if val else "UNKNOWN"

    route_tone = "pass" if exec_mode == "LIVE_API" else ("warn" if exec_mode == "MANUAL_PROTOCOL" else "info")
    val_tone = "pass" if val_status == "VALID" else ("fail" if val_status in {"REJECTED", "INVALID"} else "warn")

    latency_label = f"{float(latency):.2f}s" if isinstance(latency, (int, float)) else "N/A"
    badges = [
        render_status_badge(f"Route: {exec_mode}", route_tone),
        render_status_badge(f"Validation: {val_status}", val_tone),
        render_status_badge(f"Model: {model_used}", "muted"),
        render_status_badge(f"Latency: {latency_label}", "muted"),
    ]
    if is_stale:
        badges.append(render_status_badge("STALE — PORTFOLIO CHANGED", "fail"))

    st.markdown(
        '<div style="display:flex;gap:0.45rem;flex-wrap:wrap;margin-bottom:0.65rem;">' + "".join(badges) + "</div>",
        unsafe_allow_html=True,
    )
    if is_stale:
        st.warning("The active portfolio changed after this AI brief was generated. Regenerate to analyze the current portfolio.")

    val_errors = getattr(val, "errors", []) if val else []
    val_warnings = getattr(val, "warnings", []) if val else []
    if val_errors:
        st.error("Validation issues detected: " + "; ".join(val_errors))
    elif val_warnings:
        st.caption("Validator notices: " + "; ".join(val_warnings))


def render_manual_protocol_fallback(result: Dict[str, Any], slot_key: str) -> None:
    """If the API fell back to MANUAL_PROTOCOL, present a clean manual prompt & paste guidance box."""
    bundle = result.get("manual_prompt_bundle")
    env = result.get("envelope")
    err_msg = getattr(env, "error_message", None) if env else None
    if not bundle and getattr(env, "response_mode", "") != "MANUAL_PROTOCOL":
        return

    with st.expander("Manual Protocol Fallback — Live API Unavailable", expanded=True):
        if err_msg:
            st.warning(f"API fallback reason: {err_msg}")
        st.caption(
            "Copy the grounded prompt below into an authorized chat window if offline, or retry once live connectivity resumes."
        )
        if bundle:
            st.text_area("Grounded Prompt Bundle", value=str(bundle), height=180, key=f"manual_bundle_{slot_key}")
