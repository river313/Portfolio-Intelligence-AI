"""
ui/analysis_flows.py — Context-Specific Guided Analysis Checklists & Real Execution Progress

Responsibilities:
  - Build dynamic, supported-only analytical scope options for:
      * portfolio_analysis
      * trade_simulation
      * corporate_research
      * risk_analysis
  - Separate explanatory framing preferences from deterministic financial inputs
  - Enforce mandatory policy/refusal checks regardless of optional selections
  - Track authentic step statuses: Pending | Running | Completed | Unavailable | Failed
  - Respect cache signatures and Purdue API rate limits cleanly
"""

from __future__ import annotations

import html
from typing import Any, Callable, Dict, List, Optional

import streamlit as st

from ai.corporate_analyst import generate_corporate_research
from ai.portfolio_analyst import generate_portfolio_analysis
from core.corporate_dcf import check_dcf_eligibility, value_company
from core.mandate_engine import evaluate_mandate
from core.market_data import get_actual_unadjusted_prices, has_local_price_cache
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.sec_fundamentals import (
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.universe import UNIVERSE
from ui.state import get_active_signature
from ui.theme import COLORS

PORTFOLIO_AREAS = [
    "Portfolio performance",
    "Expected returns and potential annual dollar gains",
    "Risk and diversification",
    "Individual investment analysis",
    "Corporate valuation",
    "Investment restrictions",
    "Potential portfolio improvements",
]

TRADE_AREAS = [
    "Expected return impact",
    "Potential dollar gain or loss",
    "Portfolio allocation changes",
    "Risk and volatility changes",
    "Corporate valuation",
    "Investment restriction impact",
    "Downside scenarios",
]

CORPORATE_AREAS = [
    "Company financial performance",
    "Intrinsic valuation",
    "Operating drivers",
    "Financial risks",
    "Valuation sensitivity",
    "Portfolio implications",
]

RISK_AREAS = [
    "Concentration",
    "Risk contribution",
    "Volatility",
    "Value at Risk",
    "Liquidity",
    "Stress scenarios",
    "Investment mandate compliance",
]

MANDATORY_CHECKS_DISCLOSURE = [
    "Mandatory Mandate Compliance & Issuer Concentration Cap Check (Always Active)",
    "Unadjusted vs. Adjusted Pricing & PIT Cutoff Verification (Always Active)",
    "Unsupported DCF / ETF Look-Through UNAVAILABLE Propagation (Always Active)",
]


def get_checklist_options(workflow_type: str, target_ticker: Optional[str] = None) -> Dict[str, Any]:
    """Return dynamic, capability-aware checklist definitions for a workflow."""
    if workflow_type == "portfolio_analysis":
        return {
            "areas": list(PORTFOLIO_AREAS),
            "default_selected": list(PORTFOLIO_AREAS),
            "locked_mandatory": ["Investment restrictions"],
            "unavailable_notes": (
                {}
                if has_local_price_cache()
                else {"Portfolio performance": "60-month local price cache unavailable; forward CAPM & current holdings remain active."}
            ),
        }
    if workflow_type == "trade_simulation":
        t_up = (target_ticker or "").upper()
        unavail = {}
        if t_up and t_up in UNIVERSE and not UNIVERSE[t_up].capabilities.dcf_valuation:
            unavail["Corporate valuation"] = f"DCF valuation unavailable for {t_up}: {UNIVERSE[t_up].capabilities.limitation_note}"
        return {
            "areas": list(TRADE_AREAS),
            "default_selected": list(TRADE_AREAS),
            "locked_mandatory": ["Investment restriction impact"],
            "unavailable_notes": unavail,
        }
    if workflow_type == "corporate_research":
        t_up = (target_ticker or "IREN").upper()
        unavail = {}
        if t_up in UNIVERSE:
            caps = UNIVERSE[t_up].capabilities
            if not caps.dcf_valuation:
                msg = f"DCF refused/unsupported for {t_up} ({caps.dcf_status_label})."
                unavail["Intrinsic valuation"] = msg
                unavail["Valuation sensitivity"] = msg
            if not caps.legend_screening:
                unavail["Company financial performance"] = f"SEC 10-K financials unavailable for pooled security {t_up}."
            if not caps.ai_disclosure_review:
                unavail["Financial risks"] = f"No verified 10-K disclosure snapshot registered for {t_up}."
        return {
            "areas": list(CORPORATE_AREAS),
            "default_selected": list(CORPORATE_AREAS),
            "locked_mandatory": [],
            "unavailable_notes": unavail,
        }
    if workflow_type == "risk_analysis":
        return {
            "areas": list(RISK_AREAS),
            "default_selected": list(RISK_AREAS),
            "locked_mandatory": ["Investment mandate compliance"],
            "unavailable_notes": {},
        }
    raise ValueError(f"Unsupported workflow_type '{workflow_type}'.")


def render_progress_status_panel(steps: List[Dict[str, str]], title: str = "Analytical Execution Progress") -> None:
    """Render truthful step-by-step execution states: Pending | Running | Completed | Unavailable | Failed."""
    if not steps:
        return
    tone_map = {
        "Pending": ("pi-badge-muted", COLORS["text_secondary"]),
        "Running": ("pi-badge-info", COLORS["accent"]),
        "Completed": ("pi-badge-pass", COLORS["positive"]),
        "Unavailable": ("pi-badge-warn", COLORS["warning"]),
        "Failed": ("pi-badge-fail", COLORS["negative"]),
    }
    rows_html = []
    for step in steps:
        status = step.get("status", "Pending")
        cls, color = tone_map.get(status, ("pi-badge-muted", COLORS["text_secondary"]))
        detail = step.get("detail", "")
        det_html = f'<div style="font-size:0.78rem;color:{COLORS["text_secondary"]};margin-top:0.15rem;">{html.escape(detail)}</div>' if detail else ""
        rows_html.append(
            f"""
            <div style="display:flex;justify-content:space-between;align-items:flex-start;padding:0.45rem 0;border-bottom:1px solid {COLORS['border']};">
              <div>
                <div style="font-size:0.86rem;font-weight:500;color:{COLORS['text_primary']};">{html.escape(step.get('label', ''))}</div>
                {det_html}
              </div>
              <span class="pi-badge {cls}" style="color:{color};">{html.escape(status)}</span>
            </div>
            """
        )
    st.markdown(
        f"""
        <div class="pi-card">
          <div class="pi-section-label" style="margin-top:0;">{html.escape(title)}</div>
          {''.join(rows_html)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_guided_configuration_panel(
    workflow_type: str,
    prefix: str,
    target_ticker: Optional[str] = None,
    show_preferences: bool = True,
) -> Dict[str, Any]:
    """
    Render compact, dynamic analysis checklist + framing preferences without altering math.
    Mandatory checks remain active regardless of optional checkboxes.
    """
    cfg = get_checklist_options(workflow_type, target_ticker=target_ticker)
    selected_areas: List[str] = []

    with st.container(border=True):
        st.markdown("#### Configure Analysis Scope")
        st.caption(
            "Prepopulated from your active portfolio. Mandatory compliance & pricing checks always run; "
            "optional areas tailor the sections displayed in your briefing."
        )

        cols = st.columns(2)
        for idx, area in enumerate(cfg["areas"]):
            locked = area in cfg["locked_mandatory"]
            unavail_msg = cfg["unavailable_notes"].get(area)
            label = f"{area} (Mandatory)" if locked else (f"{area} (Unavailable)" if unavail_msg else area)
            with cols[idx % 2]:
                checked = st.checkbox(
                    label,
                    value=True if locked else (False if unavail_msg else st.session_state.get(f"{prefix}_area_{idx}", area in cfg["default_selected"])),
                    disabled=locked or bool(unavail_msg),
                    key=f"{prefix}_area_{idx}",
                    help=unavail_msg if unavail_msg else ("Mandatory safeguard required for financial accuracy." if locked else None),
                )
                if locked or checked:
                    selected_areas.append(area)

        prefs: Dict[str, str] = {}
        if show_preferences:
            st.markdown('<div class="pi-section-label">Explanatory Preferences (Framing Only — Never Alters Calculations or Mandate Rules)</div>', unsafe_allow_html=True)
            p1, p2, p3, p4 = st.columns(4)
            with p1:
                prefs["objective"] = st.selectbox(
                    "Objective",
                    ["Balanced Growth & Income", "Capital Preservation", "Long-Term Growth", "Income Focus"],
                    key=f"{prefix}_pref_obj",
                )
            with p2:
                prefs["horizon"] = st.selectbox(
                    "Horizon",
                    ["Medium-Term (3-5 Years)", "Short-Term (1-3 Years)", "Long-Term (5+ Years)"],
                    key=f"{prefix}_pref_hor",
                )
            with p3:
                prefs["risk_tolerance"] = st.selectbox(
                    "Risk Tolerance",
                    ["Moderate", "Conservative", "Growth-Oriented"],
                    key=f"{prefix}_pref_risk",
                )
            with p4:
                prefs["depth"] = st.selectbox(
                    "Analysis Depth",
                    ["Standard Briefing", "Concise Briefing", "Comprehensive Institutional"],
                    key=f"{prefix}_pref_depth",
                )

    return {
        "selected_areas": selected_areas,
        "preferences": prefs,
        "unavailable_notes": cfg["unavailable_notes"],
    }


def execute_portfolio_guided_analysis(
    portfolio,
    selected_areas: List[str],
    preferences: Dict[str, str],
    force_refresh_ai: bool = False,
    progress_callback: Optional[Callable[[List[Dict[str, str]]], None]] = None,
) -> Dict[str, Any]:
    """
    Execute real deterministic portfolio/corporate/mandate engines and validated AI synthesis,
    tracking honest step statuses (Pending -> Running -> Completed | Unavailable | Failed).
    """
    sig = get_active_signature()
    steps: List[Dict[str, str]] = [
        {"key": "analytics", "label": "Portfolio Performance, Return & Risk Engine", "status": "Pending", "detail": ""},
        {"key": "mandate", "label": "Mandatory Investment Restriction Check", "status": "Pending", "detail": ""},
        {"key": "history", "label": "60-Month Historical Wealth Series", "status": "Pending", "detail": ""},
        {"key": "valuations", "label": "Corporate Valuation & SEC Screens (Held Stocks)", "status": "Pending", "detail": ""},
        {"key": "ai_brief", "label": "AI Portfolio Analyst Synthesis & Validation", "status": "Pending", "detail": ""},
    ]

    def _emit():
        if progress_callback:
            progress_callback(list(steps))

    _emit()

    # Step 1: Deterministic analytics
    steps[0]["status"] = "Running"
    _emit()
    analytics = analyze_portfolio(portfolio)
    steps[0]["status"] = "Completed"
    steps[0]["detail"] = f"Total ${analytics['total_value']:,.0f} | Net Exp Return {analytics['modeled_forward']['net_expected_return_pct']:.2f}%"
    _emit()

    # Step 2: Mandatory mandate evaluation (always executed)
    steps[1]["status"] = "Running"
    _emit()
    stress_res = st.session_state.get("last_stress_result")
    scen_loss = (
        stress_res.get("portfolio_pct_impact")
        if stress_res and stress_res.get("corporate_validation_passed") and stress_res.get("portfolio_scenario_status") == "COMPUTED"
        else None
    )
    mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=scen_loss)
    steps[1]["status"] = "Completed"
    steps[1]["detail"] = mandate["overall_verdict"]
    _emit()

    # Step 3: Historical monthly cache series
    steps[2]["status"] = "Running"
    _emit()
    hist_series = compute_portfolio_historical_series(portfolio)
    if hist_series.get("available"):
        steps[2]["status"] = "Completed"
        steps[2]["detail"] = f"Window {hist_series.get('window', '')}"
    else:
        steps[2]["status"] = "Unavailable"
        steps[2]["detail"] = "Local 60M price cache absent; trailing return curves marked unavailable."
    _emit()

    # Step 4: Corporate valuations for held equities
    steps[3]["status"] = "Running"
    _emit()
    held_equities = [h.ticker for h in portfolio.holdings if h.quantity > 0 and UNIVERSE[h.ticker].asset_class == "equity" and not UNIVERSE[h.ticker].exempt_from_issuer_limit]
    prices = get_actual_unadjusted_prices()
    valuations: Dict[str, Any] = {}
    if not held_equities:
        steps[3]["status"] = "Unavailable"
        steps[3]["detail"] = "No direct single-company equity positions held."
    else:
        sup_count = 0
        for tk in held_equities:
            val_res = value_company(tk, market_price=prices.get(tk), as_of_date=portfolio.as_of_date)
            screens = {}
            if UNIVERSE[tk].capabilities.legend_screening:
                fin = extract_company_financials(tk, market_price=prices.get(tk))
                screens = {
                    "buffett": evaluate_buffett_checks(fin.rows),
                    "graham": evaluate_graham_checks(fin.rows),
                    "burry": evaluate_burry_checks(fin.rows),
                }
            valuations[tk] = {"valuation": val_res, "screens": screens, "refusal": check_dcf_eligibility(tk)}
            if val_res.dcf_supported:
                sup_count += 1
        steps[3]["status"] = "Completed" if sup_count > 0 else "Unavailable"
        steps[3]["detail"] = f"DCF evaluated for {sup_count}/{len(held_equities)} held equities ({', '.join(held_equities)})."
    _emit()

    # Step 5: AI Portfolio Analyst (reuses non-stale valid cache unless force_refresh_ai)
    steps[4]["status"] = "Running"
    _emit()
    cached_pa = st.session_state.get("ai_results", {}).get("portfolio_analysis")
    if (
        not force_refresh_ai
        and cached_pa
        and cached_pa.get("portfolio_signature") == sig
        and cached_pa.get("validation")
        and cached_pa["validation"].is_valid
    ):
        ai_res = cached_pa
        steps[4]["status"] = "Completed"
        steps[4]["detail"] = "Reused validated session briefing matching current portfolio signature."
    else:
        ai_res = generate_portfolio_analysis(portfolio, scenario_loss_pct=scen_loss)
        st.session_state["ai_results"]["portfolio_analysis"] = ai_res
        val_obj = ai_res.get("validation")
        env_obj = ai_res.get("envelope")
        if env_obj and env_obj.response_mode == "UNAVAILABLE":
            steps[4]["status"] = "Unavailable"
            steps[4]["detail"] = env_obj.error_message or "Live AI endpoint unavailable."
        elif val_obj and val_obj.is_valid:
            steps[4]["status"] = "Completed"
            steps[4]["detail"] = f"{env_obj.response_mode} | VALID ({env_obj.latency_sec or 0:.1f}s)"
        else:
            steps[4]["status"] = "Failed"
            steps[4]["detail"] = "; ".join(val_obj.errors) if val_obj else "Validation failed."
    _emit()

    # Optional Corporate 10-K AI Research slot reused if already run
    corp_ai = {
        tk: st.session_state.get("ai_results", {}).get(f"corporate_research_{tk}")
        for tk in held_equities
        if st.session_state.get("ai_results", {}).get(f"corporate_research_{tk}")
    }

    return {
        "portfolio_signature": sig,
        "portfolio": portfolio,
        "analytics": analytics,
        "mandate": mandate,
        "historical_series": hist_series,
        "valuations": valuations,
        "ai_result": ai_res,
        "corporate_ai": corp_ai,
        "selected_areas": list(selected_areas),
        "preferences": dict(preferences),
        "execution_steps": steps,
    }
