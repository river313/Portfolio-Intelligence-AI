"""
ui/pages/transparency.py — Methodology, Provenance & Isolated Developer Technical Inspector
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pandas as pd
import streamlit as st

from ai.client import get_ai_config, get_rate_limit_status
from core.market_data import has_local_price_cache, load_pit_macro_value
from core.universe import COMMON_AS_OF_DATE, UNIVERSE
from ui.components import render_kpi_row, render_page_header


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

    render_page_header(
        "Transparency & Verification Center",
        "Audit data sources, modeling boundaries, security guardrails, and raw AI/engine outputs in one isolated view.",
        badges=[
            (f"As-Of Cutoff: {COMMON_AS_OF_DATE}", "info"),
            (f"Commit: {commit_sha}", "muted"),
        ],
    )

    render_kpi_row(
        [
            {"label": "Active AI Model", "value": str(cfg.get("model", "Unknown")), "sub": f"API Key Configured: {'YES' if cfg.get('api_key_configured') else 'NO'}", "tone": "pass" if cfg.get("api_key_configured") else "warn"},
            {"label": "Rate Limit Budget", "value": f"{rate['remaining_last_60s']} / {rate['limit_per_min']}", "sub": f"Used in last 60s: {rate['used_last_60s']}", "tone": "info"},
            {"label": "Local Price History Cache", "value": "PRESENT" if cache_ok else "FALLBACK ONLY", "sub": "60M covariance & wealth index", "tone": "pass" if cache_ok else "warn"},
            {"label": "Unadjusted vs. Adjusted Pricing", "value": "SEPARATED", "sub": "Unadjusted for shares; Adj for returns", "tone": "pass"},
        ]
    )

    st.subheader("1. Methodology & Point-in-Time Data Sources")
    dgs10 = load_pit_macro_value("DGS10")
    fedfunds = load_pit_macro_value("FEDFUNDS")
    sources = [
        {"Component": "Common Data Cutoff", "Source / Policy": f"Strict PIT cutoff {COMMON_AS_OF_DATE}", "Notes": "No market prices, macro releases, or SEC filings after cutoff are admitted."},
        {"Component": "10Y Treasury Yield (DGS10)", "Source / Policy": f"{dgs10.get('value')}% (obs {dgs10.get('observation_date')})", "Notes": "Used as risk-free rate anchor for CAPM modeled forward returns."},
        {"Component": "Fed Funds Cash Rate (FEDFUNDS)", "Source / Policy": f"{fedfunds.get('value')}% (obs {fedfunds.get('observation_date')})", "Notes": "Applied to uninvested cash sweep yield."},
        {"Component": "SEC EDGAR Financials & 10-K Excerpts", "Source / Policy": "Verified local EDGAR XBRL & filing snapshots", "Notes": "Audited historical facts separated strictly from forward assumptions and AI proposals."},
        {"Component": "AI Validation & Safety Rules", "Source / Policy": "Numeric allowlist + citation quote check + human gate", "Notes": "AI proposals require explicit human confirmation before deterministic execution."},
    ]
    st.dataframe(pd.DataFrame(sources), use_container_width=True, hide_index=True)

    st.subheader("2. Universe Capability & Limitation Matrix")
    cap_rows = []
    for tkr, meta in UNIVERSE.items():
        caps = meta.capabilities
        cap_rows.append(
            {
                "Ticker": tkr,
                "Name": meta.name,
                "Asset Class": meta.asset_class,
                "Legend Screens": "Yes" if caps.legend_screening else "No",
                "DCF Eligible": "Yes" if caps.dcf_valuation else "Refused / No",
                "10-K AI Review": "Yes" if caps.ai_disclosure_review else "No",
                "Limitation Note": caps.limitation_note,
            }
        )
    st.dataframe(pd.DataFrame(cap_rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("3. Technical Developer Inspector (Isolated Raw Outputs)")
    st.caption("Raw JSON structures, numeric allowlists, and prompt SHA-256 digests are intentionally isolated here to keep client workflows uncluttered.")

    ai_results = st.session_state.get("ai_results", {})
    if not ai_results:
        st.info("No AI responses generated in this session yet.")
    else:
        for slot_name, res in ai_results.items():
            if not isinstance(res, dict) or "validation" not in res:
                continue
            val = res["validation"]
            env = res.get("envelope")
            with st.expander(f"Slot `{slot_name}` — {getattr(env, 'response_mode', 'N/A')} | {val.status}"):
                st.write(f"Portfolio Signature: `{res.get('portfolio_signature', 'N/A')}`")
                if env:
                    lat = f"{env.latency_sec:.2f}s" if isinstance(env.latency_sec, (int, float)) else "N/A"
                    st.write(f"Endpoint: `{env.endpoint}` | Model: `{env.model}` | Latency: `{lat}`")
                st.write("Validator Summary:", {
                    "status": val.status,
                    "errors": val.errors,
                    "warnings": val.warnings,
                    "rejected_claims": val.rejected_claims,
                    "validated_scenarios_count": len(val.validated_scenarios),
                })
                if env and env.parsed_json:
                    st.code(json.dumps(env.parsed_json, indent=2, default=str), language="json")
                elif env and env.raw_text:
                    st.text(env.raw_text)
