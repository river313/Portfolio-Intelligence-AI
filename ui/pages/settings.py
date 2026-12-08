"""
ui/pages/settings.py — Secondary Section: AI Configuration, Quota & Technical Inspector
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import streamlit as st

from ai.client import get_ai_config, get_rate_limit_status
from core.market_data import has_local_price_cache
from ui.components import render_eyebrow_header, render_kpi_row


def _current_git_commit() -> str:
    try:
        repo_root = Path(__file__).resolve().parents[2]
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        return out.decode("utf-8").strip() or "Unavailable"
    except Exception:
        return "Unavailable (non-git checkout)"


def render() -> None:
    cfg = get_ai_config()
    rate = get_rate_limit_status()
    cache_ok = has_local_price_cache()
    commit_sha = _current_git_commit()

    render_eyebrow_header(
        "Application Settings",
        "Settings & Technical Diagnostics",
        "Inspect active Purdue GenAI Studio configuration, rate limits, framing preferences, and isolated raw AI diagnostics.",
        badges=[(f"Commit: {commit_sha}", "muted")],
    )

    render_kpi_row(
        [
            {"label": "Configured Model", "value": str(cfg.get("model", "N/A")), "sub": f"Endpoint: {cfg.get('base_url', '')}", "tone": "info"},
            {"label": "API Key Status", "value": "CONFIGURED" if cfg.get("api_key_configured") else "MISSING (MANUAL)", "sub": "Loaded safely from .env (never displayed)", "tone": "pass" if cfg.get("api_key_configured") else "warn"},
            {"label": "Purdue Quota Remaining", "value": f"{rate['remaining_last_60s']} / {rate['limit_per_min']}", "sub": f"Used last 60s: {rate['used_last_60s']}", "tone": "info"},
            {"label": "60M Price Cache", "value": "PRESENT" if cache_ok else "FALLBACK ONLY", "sub": "data/cache/prices", "tone": "pass" if cache_ok else "warn"},
        ]
    )

    st.subheader("Default AI Explanation Style")
    options = ["Both (Plain-English & Institutional)", "Beginner Plain-English", "Institutional Professional"]
    cur = st.session_state.get("ai_explanation_mode", options[0])
    chosen = st.radio("Select default explanation detail level across AI Workspace:", options, index=options.index(cur) if cur in options else 0, key="set_exp_mode")
    st.session_state["ai_explanation_mode"] = chosen

    st.divider()
    with st.expander("Technical Developer Inspector (Isolated Raw JSON & Validator Traces)", expanded=False):
        ai_results = st.session_state.get("ai_results", {})
        slots = [(k, v) for k, v in ai_results.items() if isinstance(v, dict) and "validation" in v]
        if not slots:
            st.info("No AI responses generated in this session yet.")
        else:
            for slot_name, res in slots:
                val = res["validation"]
                env = res.get("envelope")
                audit = res.get("corrective_audit") or {}
                with st.expander(f"Slot `{slot_name}` — {getattr(env, 'response_mode', 'N/A')} | {val.status}"):
                    st.write("Signature:", res.get("portfolio_signature", "N/A"))
                    if env:
                        lat = f"{env.latency_sec:.2f}s" if isinstance(env.latency_sec, (int, float)) else "N/A"
                        st.write(f"Endpoint: `{env.endpoint}` | Model: `{env.model}` | Latency: `{lat}`")
                    st.write(
                        "Validator Diagnostics:",
                        {
                            "status": val.status,
                            "errors": val.errors,
                            "warnings": val.warnings,
                            "rejected_claims": val.rejected_claims,
                            "validated_scenarios": len(val.validated_scenarios),
                            "corrective_audit": audit,
                        },
                    )
                    if env and env.parsed_json:
                        st.code(json.dumps(env.parsed_json, indent=2, default=str), language="json")
                    elif env and env.raw_text:
                        st.text(env.raw_text)
