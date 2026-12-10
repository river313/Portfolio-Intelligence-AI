"""
core/mandate_engine.py — Configurable Portfolio Mandate & Policy Compliance Engine

Adapted and repaired from Project-2/modules/mandate.py (Project-2@6d7c9310583eb61aaf7316fe0a2738f6eee4d890).

Key Repairs & Extensions:
  1. Removes hardcoded Meridian Foundation constants as universal rules; all limits
     are read dynamically from portfolio.constraints (MandateConstraints).
  2. Removes legacy hardcoded `liquid_pass=True` and `issuer_pass=True` stubs.
  3. Explicitly distinguishes Direct Corporate Issuer Exposure from Total Look-Through
     Economic Exposure when pooled ETFs (SPY, QQQ, ACWI, LQD) are held — never claims
     complete underlying issuer/sector compliance without look-through constituent data.
  4. Uses explicit four-state statuses: PASS, FAIL, NOT APPLICABLE, UNAVAILABLE.
  5. Separates Mandatory Hard Constraints from Optional Objectives / Preferences.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.models import MandateConstraints, Portfolio


def get_mandate_presets() -> Dict[str, MandateConstraints]:
    """Return standard configurable institutional mandate presets for portfolio creation."""
    return {
        "Custom Balanced Portfolio": MandateConstraints(
            preset_name="Custom Balanced Portfolio",
            benchmark_ticker="SPY",
            target_net_return_pct=6.5,
            min_cash_pct=0.0,
            min_reserve_pct=3.0,
            min_liquidity_pct=90.0,
            max_single_issuer_pct=8.0,
            max_equity_pct=100.0,
            max_volatility_pct=None,
            downside_alert_pct=10.0,
        ),
        "Institutional Conservative Reserve": MandateConstraints(
            preset_name="Institutional Conservative Reserve",
            benchmark_ticker="SPY",
            target_net_return_pct=5.5,
            min_cash_pct=5.0,
            min_reserve_pct=20.0,
            min_liquidity_pct=95.0,
            max_single_issuer_pct=5.0,
            max_equity_pct=65.0,
            max_volatility_pct=12.0,
            downside_alert_pct=8.0,
        ),
        "Growth & AI Innovation Mandate": MandateConstraints(
            preset_name="Growth & AI Innovation Mandate",
            benchmark_ticker="QQQ",
            target_net_return_pct=8.0,
            min_cash_pct=2.0,
            min_reserve_pct=5.0,
            min_liquidity_pct=90.0,
            max_single_issuer_pct=12.0,
            max_sector_pct=45.0,
            max_equity_pct=95.0,
            max_volatility_pct=22.0,
            downside_alert_pct=15.0,
        ),
    }


def evaluate_mandate(
    portfolio: Portfolio,
    analytics: Dict[str, Any],
    scenario_loss_pct: Optional[float] = None,
    turnover_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Evaluate a Portfolio and its analytics against configurable MandateConstraints.
    """
    c = portfolio.constraints
    rules: List[Dict[str, Any]] = []

    def _add(rule_id: str, name: str, category: str, status: str, actual: str, limit: str, detail: str) -> None:
        rules.append({
            "rule_id": rule_id,
            "name": name,
            "category": category,  # MANDATORY | OBJECTIVE_PREFERENCE | LOOKTHROUGH_AUDIT
            "status": status,      # PASS | FAIL | NOT APPLICABLE | UNAVAILABLE
            "actual": actual,
            "limit": limit,
            "detail": detail,
        })

    # 1. Weights Sum to 100%
    w_sum_pct = sum(analytics["weights"].values()) * 100.0
    sum_ok = abs(w_sum_pct - 100.0) < 0.05
    _add(
        "M1_FULL_INVESTMENT",
        "Weights Sum to 100%",
        "MANDATORY",
        "PASS" if sum_ok else "FAIL",
        f"{w_sum_pct:.2f}%",
        "100.00%",
        "Total cash + market positions sum to 100% of portfolio value.",
    )

    # 2. Long-Only / No Leverage
    min_w_pct = min(analytics["weights"].values()) * 100.0
    if c.allow_short:
        _add("M2_LONG_ONLY", "Long-Only Restriction", "MANDATORY", "NOT APPLICABLE", f"{min_w_pct:.2f}%", "Shorting Allowed", "Mandate permits short positions.")
    else:
        lo_ok = min_w_pct >= -1e-5
        _add(
            "M2_LONG_ONLY",
            "Long-Only Restriction",
            "MANDATORY",
            "PASS" if lo_ok else "FAIL",
            f"{min_w_pct:.2f}%",
            ">= 0.00%",
            "No short positions or negative weights permitted.",
        )

    # 3. Minimum Cash Allocation
    cash_pct = analytics["cash_weight_pct"]
    if c.min_cash_pct <= 0.0:
        _add("M3_MIN_CASH", "Minimum Cash Balance", "MANDATORY", "NOT APPLICABLE", f"{cash_pct:.2f}%", "0.00% (No Floor)", "No hard uninvested cash floor configured.")
    else:
        cash_ok = cash_pct >= (c.min_cash_pct - 1e-4)
        _add("M3_MIN_CASH", "Minimum Cash Balance", "MANDATORY", "PASS" if cash_ok else "FAIL", f"{cash_pct:.2f}%", f">= {c.min_cash_pct:.2f}%", "Uninvested USD cash cushion.")

    # 4. Reserve-Eligible Allocation Floor (Cash + Sovereign T-Bills/Treasuries)
    res_pct = analytics["reserve_eligible_pct"]
    if c.min_reserve_pct <= 0.0:
        _add("M4_RESERVE_FLOOR", "Reserve-Eligible Floor", "MANDATORY", "NOT APPLICABLE", f"{res_pct:.2f}%", "0.00%", "No sovereign reserve floor configured.")
    else:
        res_ok = res_pct >= (c.min_reserve_pct - 1e-4)
        _add(
            "M4_RESERVE_FLOOR",
            "Reserve-Eligible Floor",
            "MANDATORY",
            "PASS" if res_ok else "FAIL",
            f"{res_pct:.2f}%",
            f">= {c.min_reserve_pct:.2f}%",
            "Cash + daily-liquid U.S. sovereign instruments (BIL, IEF).",
        )

    # 5. Liquidity Window Check
    liq_pct = analytics["liquid_within_window_pct"]
    liq_ok = liq_pct >= (c.min_liquidity_pct - 1e-4)
    _add(
        "M5_LIQUIDITY",
        f"{c.liquidity_window_days}-Day Liquidity Floor",
        "MANDATORY",
        "PASS" if liq_ok else "FAIL",
        f"{liq_pct:.2f}%",
        f">= {c.min_liquidity_pct:.2f}%",
        f"Positions redeemable within {c.liquidity_window_days} business days.",
    )

    # 6. Direct Single Corporate Issuer Concentration (individual stocks — unrounded precision!)
    total_val = portfolio.total_value if portfolio.total_value > 0 else analytics.get("total_value", 0.0)
    exact_issuer_usd: Dict[str, float] = {}
    for h in portfolio.holdings:
        if not h.exempt_from_issuer_limit:
            exact_issuer_usd[h.issuer] = exact_issuer_usd.get(h.issuer, 0.0) + h.market_value
    exact_issuer_pct = {iss: (val / total_val) * 100.0 for iss, val in exact_issuer_usd.items()} if total_val > 0 else {}
    max_iss_exact = max(exact_issuer_pct.values(), default=0.0)
    max_iss = max_iss_exact
    iss_ok = max_iss_exact <= (c.max_single_issuer_pct + 1e-6)
    max_iss_dollars = (c.max_single_issuer_pct / 100.0) * total_val
    issuer_breaches = []
    for p in analytics.get("positions", []):
        if not p.get("exempt_from_issuer_limit", False):
            ex_pct = exact_issuer_pct.get(p["issuer"], 0.0)
            if ex_pct > (c.max_single_issuer_pct + 1e-6):
                raw_excess = max(0.0, exact_issuer_usd.get(p["issuer"], p["market_value"]) - max_iss_dollars)
                pct_str = f"{ex_pct:.4f}%" if ex_pct < (c.max_single_issuer_pct + 0.01) else f"{ex_pct:.2f}%"
                issuer_breaches.append(
                    f"{p['issuer']} [{p['ticker']}] ({pct_str} > {c.max_single_issuer_pct:.2f}%, excess ${raw_excess:,.2f})"
                )
    actual_iss_str = f"{max_iss_exact:.4f}%" if (not iss_ok and max_iss_exact < (c.max_single_issuer_pct + 0.01)) else f"{max_iss_exact:.2f}%"
    iss_detail = (
        f"Breaching direct issuer(s): {'; '.join(issuer_breaches)}."
        if issuer_breaches
        else "Maximum direct single-company exposure across individual stock holdings."
    )
    _add(
        "M6_DIRECT_ISSUER_CAP",
        "Direct Single-Issuer / Single-Stock Ceiling",
        "MANDATORY",
        "PASS" if iss_ok else "FAIL",
        actual_iss_str,
        f"<= {c.max_single_issuer_pct:.2f}%",
        iss_detail,
    )

    # 7. Underlying Pooled-Fund Look-Through Audit (honest gap!)
    if analytics["pooled_fund_lookthrough_available"]:
        _add(
            "M7_LOOKTHROUGH_ISSUER",
            "Total Underlying Look-Through Exposure",
            "LOOKTHROUGH_AUDIT",
            "PASS",
            f"{max_iss:.2f}%",
            f"<= {c.max_single_issuer_pct:.2f}%",
            "Portfolio holds no pooled ETFs; direct exposure equals total economic exposure.",
        )
    else:
        _add(
            "M7_LOOKTHROUGH_ISSUER",
            "Total Underlying Look-Through Exposure",
            "LOOKTHROUGH_AUDIT",
            "UNAVAILABLE",
            "Look-through constituent weights unavailable",
            f"<= {c.max_single_issuer_pct:.2f}%",
            (
                "Pooled ETFs (e.g., SPY/QQQ/ACWI/LQD) hold underlying AAPL/MSFT/NVDA/JPM weights that "
                "cannot be verified without constituent holdings data; direct compliance does not prove "
                "total economic look-through compliance."
            ),
        )

    # 8. Maximum Equity Ceiling
    eq_pct = analytics["equity_weight_pct"]
    if c.max_equity_pct >= 100.0:
        _add("M8_EQUITY_CAP", "Maximum Equity Weight", "MANDATORY", "NOT APPLICABLE", f"{eq_pct:.2f}%", "100.00% (Uncapped)", "No equity ceiling configured.")
    else:
        eq_ok = eq_pct <= (c.max_equity_pct + 1e-4)
        _add("M8_EQUITY_CAP", "Maximum Equity Weight", "MANDATORY", "PASS" if eq_ok else "FAIL", f"{eq_pct:.2f}%", f"<= {c.max_equity_pct:.2f}%", "Aggregate public equity weight.")

    # 9. Optional Sector Exposure Cap
    max_sec = analytics["max_sector_pct"]
    if c.max_sector_pct is None or c.max_sector_pct >= 100.0:
        _add("M9_SECTOR_CAP", "Maximum Direct Sector Exposure", "OBJECTIVE_PREFERENCE", "NOT APPLICABLE", f"{max_sec:.2f}%", "Uncapped", "No sector ceiling configured.")
    else:
        sec_ok = max_sec <= (c.max_sector_pct + 1e-4)
        breaching_secs = [
            f"{sec} ({w:.2f}% > {c.max_sector_pct:.2f}%)"
            for sec, w in analytics["sector_allocation_pct"].items()
            if w > (c.max_sector_pct + 1e-4)
        ]
        sec_detail = (
            f"Breaching sector(s): {'; '.join(breaching_secs)}."
            if breaching_secs
            else "Largest direct sector weight (pooled ETFs tracked separately)."
        )
        _add("M9_SECTOR_CAP", "Maximum Direct Sector Exposure", "OBJECTIVE_PREFERENCE", "PASS" if sec_ok else "FAIL", f"{max_sec:.2f}%", f"<= {c.max_sector_pct:.2f}%", sec_detail)

    # 10. Optional Volatility Ceiling
    vol_pct = analytics["modeled_forward"]["annualized_volatility_pct"]
    if c.max_volatility_pct is None:
        _add("O1_MAX_VOL", "Maximum Portfolio Volatility", "OBJECTIVE_PREFERENCE", "NOT APPLICABLE", f"{vol_pct:.2f}%", "Uncapped", "No volatility cap configured.")
    else:
        vol_ok = vol_pct <= (c.max_volatility_pct + 1e-4)
        _add("O1_MAX_VOL", "Maximum Portfolio Volatility", "OBJECTIVE_PREFERENCE", "PASS" if vol_ok else "FAIL", f"{vol_pct:.2f}%", f"<= {c.max_volatility_pct:.2f}%", "Covariance-modeled annualized volatility.")

    # 11. Net Expected Return Objective
    net_ret = analytics["modeled_forward"]["net_expected_return_pct"]
    if c.target_net_return_pct is None:
        _add("O2_RETURN_HURDLE", "Net Expected Return Objective", "OBJECTIVE_PREFERENCE", "NOT APPLICABLE", f"{net_ret:.2f}%", "No Target", "No minimum net return hurdle set.")
    else:
        ret_ok = net_ret >= (c.target_net_return_pct - 1e-4)
        _add("O2_RETURN_HURDLE", "Net Expected Return Objective", "OBJECTIVE_PREFERENCE", "PASS" if ret_ok else "FAIL", f"{net_ret:.2f}%", f">= {c.target_net_return_pct:.2f}%", "Modeled CAPM/yield net return (not guaranteed).")

    # 12. Scenario Loss Threshold (propagated from corporate-to-portfolio stress bridge)
    if scenario_loss_pct is None:
        _add(
            "O3_SCENARIO_LOSS",
            "Maximum Scenario Loss Limit",
            "OBJECTIVE_PREFERENCE",
            "UNAVAILABLE",
            "Scenario not yet evaluated",
            f"<= {c.downside_alert_pct:.2f}%",
            "Corporate-to-portfolio scenario stress must be run (or failed corporate validation).",
        )
    else:
        # scenario_loss_pct is negative for a loss (e.g., -12.4%) or positive loss magnitude
        loss_mag = abs(min(0.0, scenario_loss_pct))
        scen_ok = loss_mag <= (c.downside_alert_pct + 1e-4)
        _add(
            "O3_SCENARIO_LOSS",
            "Maximum Scenario Loss Limit",
            "OBJECTIVE_PREFERENCE",
            "PASS" if scen_ok else "FAIL",
            f"-{loss_mag:.2f}%",
            f"<= {c.downside_alert_pct:.2f}% loss",
            "Integrated corporate valuation-convergence portfolio stress loss.",
        )

    # 13. Turnover Ceiling (when evaluating a proposed trade)
    if turnover_pct is not None:
        turn_ok = turnover_pct <= (c.max_turnover_pct + 1e-4)
        _add(
            "O4_TURNOVER_CAP",
            "Proposed Transaction Turnover Limit",
            "MANDATORY",
            "PASS" if turn_ok else "FAIL",
            f"{turnover_pct:.2f}%",
            f"<= {c.max_turnover_pct:.2f}%",
            "One-way portfolio turnover generated by proposed trade.",
        )

    mandatory_fails = [r for r in rules if r["category"] == "MANDATORY" and r["status"] == "FAIL"]
    pref_fails = [r for r in rules if r["category"] == "OBJECTIVE_PREFERENCE" and r["status"] == "FAIL"]
    unavailable = [r for r in rules if r["status"] == "UNAVAILABLE"]

    if mandatory_fails:
        overall_verdict = f"NON-COMPLIANT ({len(mandatory_fails)} mandatory rule failure(s))"
    elif pref_fails:
        overall_verdict = f"MANDATE PASS / OBJECTIVE BREACH ({len(pref_fails)} objective breach(es))"
    elif unavailable:
        overall_verdict = "CONDITIONAL PASS (unavailable look-through or scenario evidence disclosed)"
    else:
        overall_verdict = "COMPLIANT"

    return {
        "preset_name": c.preset_name,
        "overall_verdict": overall_verdict,
        "mandatory_compliant": len(mandatory_fails) == 0,
        "all_objectives_met": len(pref_fails) == 0,
        "mandatory_failures": [r["name"] for r in mandatory_fails],
        "objective_failures": [r["name"] for r in pref_fails],
        "unavailable_checks": [r["name"] for r in unavailable],
        "rules": rules,
    }
