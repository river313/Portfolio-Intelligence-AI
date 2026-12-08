"""
ui/pages/methodology.py — Secondary Section: Methodology, Data Provenance & Validation Rules
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.market_data import load_pit_macro_value
from core.universe import COMMON_AS_OF_DATE, UNIVERSE
from ui.components import render_eyebrow_header


def render() -> None:
    render_eyebrow_header(
        "Audit & Governance",
        "Methodology & Validation",
        "Verify point-in-time data provenance, modeling assumptions, asset coverage boundaries, and anti-fabrication safeguards.",
        badges=[(f"Common Cutoff: {COMMON_AS_OF_DATE}", "info")],
    )

    st.subheader("Point-in-Time Data & Modeling Safeguards")
    dgs10 = load_pit_macro_value("DGS10")
    fedfunds = load_pit_macro_value("FEDFUNDS")
    rows = [
        {"Rule / Component": "Strict PIT Data Cutoff", "Configuration / Source": COMMON_AS_OF_DATE, "Purpose": "Prevents look-ahead bias across market prices, FRED yields, and SEC filings."},
        {"Rule / Component": "10Y Treasury (DGS10)", "Configuration / Source": f"{dgs10.get('value')}% (obs {dgs10.get('observation_date')})", "Purpose": "Risk-free benchmark rate used in CAPM expected return estimation."},
        {"Rule / Component": "Fed Funds Cash Rate (FEDFUNDS)", "Configuration / Source": f"{fedfunds.get('value')}% (obs {fedfunds.get('observation_date')})", "Purpose": "Modeled cash sweep yield applied to Cash & Equivalents."},
        {"Rule / Component": "Pricing Separation", "Configuration / Source": "Unadjusted vs. Adjusted Split", "Purpose": "Share counts & trade prices use unadjusted close; 60M covariance & CAGR use total-return adjusted closes."},
        {"Rule / Component": "AI Numeric & Citation Validation", "Configuration / Source": "Allowlist + Quote Match + Human Gate", "Purpose": "Blocks ungrounded AI numbers/claims and mandates explicit human approval before scenario execution."},
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.subheader("Universe Coverage & Limitation Matrix")
    cap_rows = []
    for tkr, meta in UNIVERSE.items():
        caps = meta.capabilities
        cap_rows.append(
            {
                "Ticker": tkr,
                "Name": meta.name,
                "Asset Class": meta.asset_class,
                "Value Screens": "Yes" if caps.legend_screening else "No",
                "DCF Valuation": "Yes" if caps.dcf_valuation else "Refused / Unavailable",
                "10-K AI Review": "Yes" if caps.ai_disclosure_review else "No",
                "Disclosed Limitation": caps.limitation_note,
            }
        )
    st.dataframe(pd.DataFrame(cap_rows), use_container_width=True, hide_index=True)
