"""
core/corporate_dcf.py — Repaired Multi-Company 3-Statement Pro-Forma & FCFF DCF Engine

Adapted and repaired from:
  - IREN-research/Lab-10/proforma_iren.py (IREN-research@069b01b)
  - IREN-research/run_analysis.py (uncommitted copy SHA-256 EC64C9E5...)
  - IREN-research/Lab-11/sensitivity_iren.py (IREN-research@069b01b)

Key Methodological Repairs over Project 1:
  1. CapEx multiplier propagates BEFORE the 3-statement loop so PP&E, D&A, taxes,
     cash, facility draws, FCFE, and balance-sheet gap all recalculate end-to-end.
  2. Unlevered FCFF operating taxes are computed strictly from EBIT and an
     unlevered NOL carryforward schedule (removing interest tax-shield leakage).
  3. Multi-company parameterized profiles: IREN (digital infrastructure / deferred
     revenue / zero inventory) vs. AAPL (standard retail/hardware working capital,
     R&D/SG&A, buybacks & dividends). IREN assumptions are NEVER applied to AAPL.
  4. Explicit industry suitability gate: commercial banks (JPM) are refused from
     industrial FCFF DCF; deferred companies (NVDA, MSFT, COST) return 'unavailable'.
  5. Double-entry articulation (Assets - Liab - Equity == 0), minimum cash buffer,
     WACC > g, and positive terminal cash flow refusal gates are preserved.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

from core.market_data import get_actual_unadjusted_prices
from core.models import ValuationResult
from core.universe import COMMON_AS_OF_DATE, UNIVERSE


YEARS_RELATIVE = [1, 2, 3, 4, 5]


# ==============================================================================
# COMPANY-SPECIFIC AUDITED PROFILES (USD MILLIONS, EXCEPT SHARES & RATES)
# ==============================================================================

COMPANY_PROFILES: Dict[str, Dict[str, Any]] = {
    "IREN": {
        "ticker": "IREN",
        "company_name": "IREN Limited",
        "filing_source": "FY2026 Form 10-K (period ended 2026-06-30; filed 2026-08-27)",
        "forecast_years": [2027, 2028, 2029, 2030, 2031],
        "working_capital_mode": "deferred_rev_zero_inv",
        "opex_mode": "gross_margin_sga_ratio",
        "capex_mode": "explicit_schedule",
        "opening_bs": {
            "revenue": 707.007,
            "cost_of_revenue_ex_depr": 219.706,
            "cash": 5895.591,
            "restricted_cash": 1723.936,
            "ar": 21.062,
            "inventory": 0.0,
            "ppe": 6753.183,
            "other_assets": 1396.267,
            "ap": 0.0,  # Included inside other_liab per Project 1 10-K mapping
            "deferred_rev": 1842.546,
            "term_debt": 7836.740,
            "liquidity_facility": 0.0,
            "other_liab": 1925.140,
            "equity": 4185.613,
        },
        "base_assumptions": {
            "revenue_growth": [1.00, 0.50, 0.30, 0.15, 0.10],
            "gross_margin": 0.700,
            "sga_ratios": [0.55, 0.45, 0.40, 0.35, 0.35],
            "opex_ex_depr_pct_rev": 0.0,
            "depr_ratio": 0.085,
            "impairment": 0.0,
            "capex_schedule": [2500.0, 1500.0, 1000.0, 700.0, 600.0],
            "capex_pct_rev": 0.0,
            "capex_multiplier": 1.0,
            "tax_rate_normalized": 0.210,
            "nol_balance_start": 700.0,
            "deferred_rev_ratio": 0.250,
            "inv_days": 0.0,
            "ar_days": 11.0,
            "ap_days": 0.0,
            "owc_asset_ratio": 0.010,
            "owc_liab_ratio": 0.005,
            "min_cash": 500.0,
            "facility_limit": 2000.0,
            "facility_rate": 0.060,
            "debt_interest_rate": 0.045,
            "cash_yield": 0.035,
            "debt_repayment": 400.0,
            "dividends": 0.0,
            "share_buyback": 0.0,
            "equity_issuance": 0.0,
            "cost_of_equity": 0.114,
            "pretax_cost_of_debt": 0.045,
            "wacc": 0.100,
            "terminal_growth": 0.025,
            "shares_outstanding": 394.058648,
        },
        "scenarios": {
            "bear": {"gross_margin": 0.650, "revenue_growth_shift": -0.05, "capex_multiplier": 1.05},
            "base": {},
            "bull": {"gross_margin": 0.750, "revenue_growth_shift": 0.05, "capex_multiplier": 0.90},
        },
    },
    "AAPL": {
        "ticker": "AAPL",
        "company_name": "Apple Inc.",
        "filing_source": "FY2026 Form 10-K (period ended 2026-09-26; filed 2026-11-03)",
        "forecast_years": [2027, 2028, 2029, 2030, 2031],
        "working_capital_mode": "standard_ccc",
        "opex_mode": "opex_pct_rev",
        "capex_mode": "pct_of_revenue",
        "opening_bs": {
            "revenue": 478834.0,
            "cost_of_revenue_ex_depr": 245232.0,
            # Total Cash + Current & Noncurrent Marketable Securities ($36,305 + $20,417 + $80,213)
            "cash": 136935.0,
            "restricted_cash": 0.0,
            "ar": 43817.0,
            "inventory": 14541.0,
            "ppe": 52084.0,
            "other_assets": 157171.0,  # Total Assets ($404,548M) - Cash/Mkt - AR - Inv - PP&E
            "ap": 82252.0,
            "deferred_rev": 0.0,
            "term_debt": 81567.0,  # Commercial Paper ($1,997) + Curr LT Debt ($9,906) + Noncurr ($68,208) + Finance Leases ($1,456) for cross-company lease consistency with IREN
            "liquidity_facility": 0.0,
            "other_liab": 128636.0,  # Total Liab ($292,455M) - AP - Debt&FinLeases
            "equity": 112093.0,
        },
        "base_assumptions": {
            "revenue_growth": [0.080, 0.070, 0.060, 0.050, 0.045],
            "gross_margin": 0.485,           # FY26 actual 48.79%; slightly conservative for memory cost pressure
            "sga_ratios": [0.0, 0.0, 0.0, 0.0, 0.0],
            "opex_ex_depr_pct_rev": 0.130,   # FY26 R&D+SG&A (15.78%) minus D&A (2.80%) = 12.98%
            "depr_ratio": 0.2577,            # FY26 D&A ($13,423M) / Net PP&E ($52,084M)
            "impairment": 0.0,
            "capex_schedule": [0.0, 0.0, 0.0, 0.0, 0.0],
            "capex_pct_rev": 0.022,          # FY26 CapEx was 1.89% of revenue; 2.2% models AI infra build
            "capex_multiplier": 1.0,
            "tax_rate_normalized": 0.175,    # FY26 effective tax rate was 17.0%
            "nol_balance_start": 0.0,
            "deferred_rev_ratio": 0.0,
            "inv_days": 21.6,                # FY26 Inv ($14,541) / COGS ($245,232) * 365
            "ar_days": 33.4,                 # FY26 AR ($43,817) / Rev ($478,834) * 365
            "ap_days": 122.4,                # FY26 AP ($82,252) / COGS ($245,232) * 365
            "owc_asset_ratio": 0.020,
            "owc_liab_ratio": 0.025,
            "min_cash": 25000.0,
            "facility_limit": 50000.0,
            "facility_rate": 0.050,
            "debt_interest_rate": 0.040,
            "cash_yield": 0.042,
            "debt_repayment": 5000.0,
            "dividends": 16000.0,            # FY26 dividends paid: $15,721M
            "share_buyback": 85000.0,        # FY26 repurchases: $86,390M
            "equity_issuance": 0.0,
            "cost_of_equity": 0.095,         # Rf 5.08% + beta ~1.0 * ERP 4.4%
            "pretax_cost_of_debt": 0.040,
            "wacc": 0.090,                   # ~98.4% equity weight at $5.0T mkt cap vs $80.1B debt
            "terminal_growth": 0.030,
            "shares_outstanding": 14720.306, # FY26 weighted-average diluted shares (millions)
        },
        "scenarios": {
            "bear": {"gross_margin": 0.455, "revenue_growth_shift": -0.025, "capex_multiplier": 1.25},
            "base": {},
            "bull": {"gross_margin": 0.505, "revenue_growth_shift": 0.020, "capex_multiplier": 0.90},
        },
    },
}


def check_dcf_eligibility(ticker: str) -> Optional[str]:
    """Return None if DCF supported, else explicit refusal/limitation reason."""
    t_up = ticker.strip().upper()
    meta = UNIVERSE.get(t_up)
    if meta is None:
        return f"Ticker '{t_up}' is outside the supported investment universe."
    if t_up == "JPM" or meta.sector.startswith("Financials"):
        return (
            "REFUSED (Unsupported Financial Institution): JPMorgan Chase (JPM) is a commercial bank; "
            "deposits act as operating financing and industrial CapEx / working capital tags are absent. "
            "Standard industrial FCFF DCF is methodologically invalid."
        )
    if not meta.capabilities.dcf_valuation or t_up not in COMPANY_PROFILES:
        return (
            f"Valuation unavailable in MVP for {t_up}: {meta.capabilities.limitation_note or 'DCF deferred in MVP.'}"
        )
    return None


def run_company_proforma(
    ticker: str,
    custom_assumptions: Optional[Dict[str, Any]] = None,
    broken_cash_year: Optional[int] = None,
    broken_cash_value: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Execute 5-year 3-statement pro-forma projection for a supported company (IREN or AAPL).
    CapEx multiplier, revenue shifts, margin changes, and financing all propagate inside
    the annual loop so Balance Sheet articulation (Assets == Liab + Equity) holds in all years.
    """
    t_up = ticker.strip().upper()
    refusal = check_dcf_eligibility(t_up)
    if refusal:
        raise ValueError(refusal)

    profile = COMPANY_PROFILES[t_up]
    obs = deepcopy(profile["opening_bs"])
    params = deepcopy(profile["base_assumptions"])
    years = list(profile["forecast_years"])

    if custom_assumptions:
        # Apply growth shift convenience parameter if provided
        if "revenue_growth_shift" in custom_assumptions:
            shift = float(custom_assumptions["revenue_growth_shift"])
            params["revenue_growth"] = [max(-0.50, g + shift) for g in params["revenue_growth"]]
        for k, v in custom_assumptions.items():
            if k != "revenue_growth_shift":
                params[k] = v

    # Verify opening balance sheet balances before projecting
    open_assets = obs["cash"] + obs["restricted_cash"] + obs["ar"] + obs["inventory"] + obs["ppe"] + obs["other_assets"]
    open_liab_eq = obs["ap"] + obs["deferred_rev"] + obs["term_debt"] + obs["liquidity_facility"] + obs["other_liab"] + obs["equity"]
    if abs(open_assets - open_liab_eq) > 0.05:
        raise ValueError(f"Opening BS out of balance for {t_up}: gap = {open_assets - open_liab_eq:+.4f}M")

    is_list, bs_list, cf_list, fcfe_list, checks = [], [], [], [], []

    rev_prev = obs["revenue"]
    cash_prev = obs["cash"]
    restr_cash_prev = obs["restricted_cash"]
    ar_prev = obs["ar"]
    inv_prev = obs["inventory"]
    ppe_prev = obs["ppe"]
    other_assets_prev = obs["other_assets"]
    ap_prev = obs["ap"]
    def_rev_prev = obs["deferred_rev"]
    debt_prev = obs["term_debt"]
    facility_prev = obs["liquidity_facility"]
    other_liab_prev = obs["other_liab"]
    equity_prev = obs["equity"]
    nol_remaining = params["nol_balance_start"]

    for i, year in enumerate(years):
        # A. INCOME STATEMENT
        g_rate = params["revenue_growth"][i]
        revenue = rev_prev * (1.0 + g_rate)
        gross_profit = revenue * params["gross_margin"]
        cost_of_revenue = revenue - gross_profit
        depreciation = ppe_prev * params["depr_ratio"]
        impairment = params["impairment"]

        if profile["opex_mode"] == "gross_margin_sga_ratio":
            sga = gross_profit * params["sga_ratios"][i]
            opex = sga
        else:
            opex = revenue * params["opex_ex_depr_pct_rev"]

        operating_income = gross_profit - opex - depreciation - impairment

        debt_interest = debt_prev * params["debt_interest_rate"]
        facility_interest = facility_prev * params["facility_rate"]
        interest_income = cash_prev * params["cash_yield"]
        net_interest = debt_interest + facility_interest - interest_income
        pretax_income = operating_income - net_interest

        if pretax_income > 0.0:
            taxable = max(0.0, pretax_income - nol_remaining)
            nol_used = min(pretax_income, nol_remaining)
            nol_remaining -= nol_used
            tax = taxable * params["tax_rate_normalized"]
        else:
            tax = 0.0
            nol_remaining += abs(pretax_income)

        net_income = pretax_income - tax

        # B. BALANCE SHEET (EXCEPT CASH)
        if profile["capex_mode"] == "explicit_schedule":
            base_capex = params["capex_schedule"][i]
        else:
            base_capex = revenue * params["capex_pct_rev"]
        capex_yr = round(base_capex * params["capex_multiplier"], 4)

        ppe = ppe_prev + capex_yr - depreciation
        ar = revenue * (params["ar_days"] / 365.0)
        delta_ar = ar - ar_prev

        inventory = cost_of_revenue * (params["inv_days"] / 365.0) if params["inv_days"] > 0 else 0.0
        delta_inv = inventory - inv_prev

        ap = cost_of_revenue * (params["ap_days"] / 365.0) if params["ap_days"] > 0 else 0.0
        delta_ap = ap - ap_prev

        restr_cash = restr_cash_prev
        delta_rev = revenue - rev_prev
        delta_other_assets = params["owc_asset_ratio"] * delta_rev
        other_assets = other_assets_prev + delta_other_assets - impairment

        if profile["working_capital_mode"] == "deferred_rev_zero_inv":
            deferred_rev = revenue * params["deferred_rev_ratio"]
        else:
            deferred_rev = def_rev_prev
        delta_deferred_rev = deferred_rev - def_rev_prev

        delta_other_liab = params["owc_liab_ratio"] * delta_rev
        other_liab = other_liab_prev + delta_other_liab

        repayment = min(params["debt_repayment"], debt_prev)
        debt = debt_prev - repayment

        buyback = params["share_buyback"]
        dividends = params["dividends"]
        eq_issue = params["equity_issuance"]
        equity = equity_prev + net_income - dividends - buyback + eq_issue

        # C. CASH FLOW STATEMENT & FCFE
        ocf = (
            net_income
            + depreciation
            + impairment
            - delta_ar
            - delta_inv
            - delta_other_assets
            + delta_ap
            + delta_deferred_rev
            + delta_other_liab
        )
        fcfe = ocf - capex_yr - repayment
        fcfe_list.append(fcfe)

        # D. CASH LAST & LIQUIDITY FACILITY
        unadjusted_cash = cash_prev + fcfe - dividends - buyback + eq_issue
        facility = facility_prev
        facility_draw = 0.0
        facility_repay = 0.0

        if unadjusted_cash < params["min_cash"]:
            shortfall = params["min_cash"] - unadjusted_cash
            max_draw = max(0.0, params["facility_limit"] - facility_prev)
            facility_draw = min(shortfall, max_draw)
            facility = facility_prev + facility_draw
            cash = unadjusted_cash + facility_draw
        elif unadjusted_cash > params["min_cash"] and facility_prev > 0.0:
            excess = unadjusted_cash - params["min_cash"]
            facility_repay = min(excess, facility_prev)
            facility = facility_prev - facility_repay
            cash = unadjusted_cash - facility_repay
        else:
            cash = unadjusted_cash

        if broken_cash_year == year and broken_cash_value is not None:
            cash = broken_cash_value

        # E. BALANCE SHEET CHECK
        total_assets = cash + restr_cash + ar + inventory + ppe + other_assets
        total_liab = ap + deferred_rev + debt + facility + other_liab
        total_liab_equity = total_liab + equity
        bs_gap = total_assets - total_liab_equity
        min_cash_pass = cash >= (params["min_cash"] - 1e-4)

        is_list.append({
            "year": year,
            "revenue": revenue,
            "cost_of_revenue": cost_of_revenue,
            "gross_profit": gross_profit,
            "opex": opex,
            "depreciation": depreciation,
            "impairment": impairment,
            "operating_income": operating_income,
            "net_interest": net_interest,
            "pretax_income": pretax_income,
            "tax_levered": tax,
            "net_income": net_income,
        })
        bs_list.append({
            "year": year,
            "cash": cash,
            "restricted_cash": restr_cash,
            "ar": ar,
            "inventory": inventory,
            "ppe": ppe,
            "other_assets": other_assets,
            "total_assets": total_assets,
            "ap": ap,
            "deferred_rev": deferred_rev,
            "term_debt": debt,
            "facility": facility,
            "other_liab": other_liab,
            "total_liab": total_liab,
            "equity": equity,
            "total_liab_equity": total_liab_equity,
            "gap": bs_gap,
            "min_cash_pass": min_cash_pass,
        })
        cf_list.append({
            "year": year,
            "operating_cash_flow": ocf,
            "capex": capex_yr,
            "debt_repayment": repayment,
            "fcfe": fcfe,
            "delta_ar": delta_ar,
            "delta_inv": delta_inv,
            "delta_other_assets": delta_other_assets,
            "delta_ap": delta_ap,
            "delta_deferred_rev": delta_deferred_rev,
            "delta_other_liab": delta_other_liab,
            "facility_draw": facility_draw,
            "facility_repay": facility_repay,
            "ending_cash": cash,
        })
        checks.append({
            "year": year,
            "gap": bs_gap,
            "min_cash_pass": min_cash_pass,
            "cash": cash,
            "assets": total_assets,
            "liab_equity": total_liab_equity,
        })

        rev_prev, cash_prev, restr_cash_prev = revenue, cash, restr_cash
        ar_prev, inv_prev, ppe_prev, other_assets_prev = ar, inventory, ppe, other_assets
        ap_prev, def_rev_prev, debt_prev, facility_prev = ap, deferred_rev, debt, facility
        other_liab_prev, equity_prev = other_liab, equity

    return {
        "ticker": t_up,
        "years": years,
        "opening_bs": obs,
        "params": params,
        "is_list": is_list,
        "bs_list": bs_list,
        "cf_list": cf_list,
        "fcfe_list": fcfe_list,
        "checks": checks,
    }


def _assert_proforma_valid(proforma_out: Dict[str, Any]) -> None:
    """Refuse valuation on any balance sheet discrepancy or liquidity floor breach."""
    params = proforma_out["params"]
    for c in proforma_out["checks"]:
        if abs(c["gap"]) > 0.01:
            raise ValueError(
                f"MODEL REFUSAL ({proforma_out['ticker']}): Balance sheet gap ${c['gap']:+.4f}M in FY{c['year']}E."
            )
        if not c["min_cash_pass"]:
            raise ValueError(
                f"MODEL REFUSAL ({proforma_out['ticker']}): Cash ${c['cash']:.2f}M < min floor ${params['min_cash']:.2f}M in FY{c['year']}E."
            )


def calculate_fcff_dcf(
    proforma_out: Dict[str, Any],
    wacc: Optional[float] = None,
    terminal_growth: Optional[float] = None,
    shares: Optional[float] = None,
    use_unlevered_tax: bool = True,
) -> Dict[str, Any]:
    """
    Compute Enterprise FCFF DCF and Enterprise-to-Equity Bridge from articulated 3-statement output.

    When use_unlevered_tax=True (repaired methodology), unlevered operating tax is computed
    directly on EBIT (with an unlevered NOL shield), isolating operating cash flows from financing.
    """
    _assert_proforma_valid(proforma_out)
    params = proforma_out["params"]
    obs = proforma_out["opening_bs"]

    wacc_val = params["wacc"] if wacc is None else float(wacc)
    g_val = params["terminal_growth"] if terminal_growth is None else float(terminal_growth)
    shares_val = params["shares_outstanding"] if shares is None else float(shares)

    if wacc_val <= 0 or g_val >= wacc_val:
        raise ValueError(
            f"MODEL REFUSAL ({proforma_out['ticker']}): Invalid WACC/g combination "
            f"(WACC={wacc_val:.4f}, g={g_val:.4f}); Gordon Growth requires WACC > g > 0."
        )
    if shares_val <= 0:
        raise ValueError("Shares outstanding must be strictly positive.")

    unlevered_nol = params["nol_balance_start"]
    tax_rate = params["tax_rate_normalized"]

    fcff_list: List[float] = []
    pv_explicit = 0.0
    schedule: List[Dict[str, Any]] = []

    for idx, (is_r, cf_r) in enumerate(zip(proforma_out["is_list"], proforma_out["cf_list"]), start=1):
        ebit = is_r["operating_income"]
        if use_unlevered_tax:
            if ebit > 0.0:
                taxable_ebit = max(0.0, ebit - unlevered_nol)
                unlevered_nol -= min(ebit, unlevered_nol)
                op_tax = taxable_ebit * tax_rate
            else:
                op_tax = 0.0
                unlevered_nol += abs(ebit)
        else:
            op_tax = is_r["tax_levered"]

        depr = is_r["depreciation"]
        capex = cf_r["capex"]
        delta_nwc = (
            cf_r["delta_ar"]
            + cf_r["delta_inv"]
            + cf_r["delta_other_assets"]
            - cf_r["delta_ap"]
            - cf_r["delta_deferred_rev"]
            - cf_r["delta_other_liab"]
        )
        fcff = ebit - op_tax + depr - capex - delta_nwc
        fcff_list.append(fcff)
        df = (1.0 + wacc_val) ** idx
        pv_cf = fcff / df
        pv_explicit += pv_cf
        schedule.append({
            "year": is_r["year"],
            "ebit": round(ebit, 2),
            "unlevered_tax": round(op_tax, 2),
            "depr": round(depr, 2),
            "capex": round(capex, 2),
            "delta_nwc": round(delta_nwc, 2),
            "fcff": round(fcff, 2),
            "pv": round(pv_cf, 2),
        })

    terminal_fcff = fcff_list[-1]
    if terminal_fcff <= 0.0:
        raise ValueError(
            f"MODEL REFUSAL ({proforma_out['ticker']}): Year 5 FCFF is non-positive (${terminal_fcff:.2f}M); "
            "Gordon Growth terminal value on negative cash flow is refused."
        )

    tv5 = (terminal_fcff * (1.0 + g_val)) / (wacc_val - g_val)
    pv_tv = tv5 / ((1.0 + wacc_val) ** len(fcff_list))
    ev = pv_explicit + pv_tv

    cash = obs["cash"]
    debt = obs["term_debt"]
    net_debt = debt - cash
    equity_value = ev + cash - debt
    vps = equity_value / shares_val

    tv_share = round(pv_tv / ev, 4) if ev != 0 else 0.0
    if tv_share > 1.0:
        tv_flag = "HIGH_TV_DEPENDENCE_GT_100PCT"
        tv_note = (
            f"PV(Terminal Value) is {tv_share*100:.2f}% of Enterprise Value (>100%) because near-term explicit "
            f"FCFFs are negative (${pv_explicit:,.2f}M PV sum) due to front-loaded CapEx / working capital outflow."
        )
    elif tv_share > 0.75:
        tv_flag = "ELEVATED_TV_DEPENDENCE_GT_75PCT"
        tv_note = f"PV(Terminal Value) represents {tv_share*100:.2f}% of Enterprise Value (>75%); value is sensitive to WACC and g."
    else:
        tv_flag = "BALANCED"
        tv_note = f"PV(Terminal Value) represents {tv_share*100:.2f}% of Enterprise Value."

    return {
        "ticker": proforma_out["ticker"],
        "wacc": wacc_val,
        "terminal_growth": g_val,
        "shares": shares_val,
        "use_unlevered_tax": use_unlevered_tax,
        "methodology_label": "Primary Unlevered-Tax FCFF DCF" if use_unlevered_tax else "Legacy Levered-Tax FCFF Comparison (Nonstandard Educational Reference Only)",
        "fcff_list": fcff_list,
        "schedule": schedule,
        "pv_explicit_fcff": round(pv_explicit, 2),
        "terminal_value_fcff": round(tv5, 2),
        "pv_tv_fcff": round(pv_tv, 2),
        "enterprise_value": round(ev, 2),
        "cash": round(cash, 2),
        "debt": round(debt, 2),
        "net_debt": round(net_debt, 2),
        "equity_value": round(equity_value, 2),
        "value_per_share": round(vps, 2),
        "tv_share_ev": tv_share,
        "tv_dependence_flag": tv_flag,
        "tv_dependence_note": tv_note,
    }


def calculate_fcfe_comparison(proforma_out: Dict[str, Any]) -> Dict[str, Any]:
    """Secondary educational direct-equity FCFE comparison (standard unlevered-tax FCFF is primary)."""
    _assert_proforma_valid(proforma_out)
    params = proforma_out["params"]
    r_e = params["cost_of_equity"]
    g = params["terminal_growth"]
    shares = params["shares_outstanding"]
    fcfe_list = proforma_out["fcfe_list"]

    if g >= r_e:
        raise ValueError(f"Invalid cost_of_equity ({r_e}) <= g ({g}).")

    pv_explicit = sum(cf / ((1.0 + r_e) ** idx) for idx, cf in enumerate(fcfe_list, start=1))
    terminal_fcfe = fcfe_list[-1]
    if terminal_fcfe <= 0.0:
        tv, pv_tv = 0.0, 0.0
        tv_note = "Terminal FCFE <= 0; terminal value set to 0 / refused."
    else:
        tv = (terminal_fcfe * (1.0 + g)) / (r_e - g)
        pv_tv = tv / ((1.0 + r_e) ** len(fcfe_list))
        tv_note = "Gordon Growth applied on positive Year 5 FCFE."

    eq_val = pv_explicit + pv_tv
    return {
        "cost_of_equity": r_e,
        "pv_explicit_fcfe": round(pv_explicit, 2),
        "terminal_value_fcfe": round(tv, 2),
        "pv_tv_fcfe": round(pv_tv, 2),
        "equity_value": round(eq_val, 2),
        "value_per_share": round(eq_val / shares, 2),
        "tv_note": tv_note,
    }


def value_company(
    ticker: str,
    custom_assumptions: Optional[Dict[str, Any]] = None,
    market_price: Optional[float] = None,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> ValuationResult:
    """
    Full valuation entry point returning a ValuationResult with Bull/Base/Bear scenarios.
    Refuses unsupported industries (JPM) or deferred MVP tickers cleanly.
    """
    t_up = ticker.strip().upper()
    refusal = check_dcf_eligibility(t_up)
    if refusal:
        actual_px = market_price
        if actual_px is None and t_up in UNIVERSE:
            try:
                actual_px = get_actual_unadjusted_prices(as_of_date).get(t_up)
            except Exception:
                actual_px = None
        return ValuationResult(
            ticker=t_up,
            as_of_date=as_of_date,
            dcf_supported=False,
            refusal_reason=refusal,
            market_price=actual_px,
        )

    if market_price is None:
        market_price = get_actual_unadjusted_prices(as_of_date).get(t_up)

    profile = COMPANY_PROFILES[t_up]
    base_pf = run_company_proforma(t_up, custom_assumptions=custom_assumptions)
    base_dcf = calculate_fcff_dcf(base_pf, use_unlevered_tax=True)
    base_fcfe = calculate_fcfe_comparison(base_pf)

    # Bear and Bull scenarios (respecting any base custom override first, then scenario delta)
    def _run_case(case_key: str) -> Optional[float]:
        merged = dict(custom_assumptions or {})
        merged.update(profile["scenarios"][case_key])
        try:
            pf = run_company_proforma(t_up, custom_assumptions=merged)
            return calculate_fcff_dcf(pf, use_unlevered_tax=True)["value_per_share"]
        except ValueError:
            return None

    bear_vps = _run_case("bear")
    bull_vps = _run_case("bull")
    max_gap = max(abs(c["gap"]) for c in base_pf["checks"])
    upside_pct = ((base_dcf["value_per_share"] / market_price) - 1.0) * 100.0 if market_price else None
    fcfe_upside_pct = ((base_fcfe["value_per_share"] / market_price) - 1.0) * 100.0 if market_price else None

    return ValuationResult(
        ticker=t_up,
        as_of_date=as_of_date,
        dcf_supported=True,
        refusal_reason=None,
        market_price=market_price,
        fcff_base_per_share=base_dcf["value_per_share"],
        fcff_bull_per_share=bull_vps,
        fcff_bear_per_share=bear_vps,
        fcfe_base_per_share=base_fcfe["value_per_share"],
        enterprise_value_m=base_dcf["enterprise_value"],
        equity_value_m=base_dcf["equity_value"],
        net_debt_m=base_dcf["net_debt"],
        shares_m=base_dcf["shares"],
        wacc=base_dcf["wacc"],
        terminal_growth=base_dcf["terminal_growth"],
        balance_sheet_balanced=(max_gap <= 0.01),
        max_bs_gap_m=round(max_gap, 4),
        dcf_upside_downside_pct=round(upside_pct, 2) if upside_pct is not None else None,
        fcfe_upside_downside_pct=round(fcfe_upside_pct, 2) if fcfe_upside_pct is not None else None,
    )


def run_dcf_sensitivity(ticker: str) -> Dict[str, Any]:
    """Run one-at-a-time sensitivity analysis across Gross Margin, Revenue Growth, CapEx, and WACC."""
    t_up = ticker.strip().upper()
    refusal = check_dcf_eligibility(t_up)
    if refusal:
        raise ValueError(refusal)

    profile = COMPANY_PROFILES[t_up]
    base_gm = profile["base_assumptions"]["gross_margin"]
    base_wacc = profile["base_assumptions"]["wacc"]
    gm_step = 0.05 if t_up == "IREN" else 0.02
    rev_step = 0.05 if t_up == "IREN" else 0.02

    base_vps = calculate_fcff_dcf(run_company_proforma(t_up))["value_per_share"]

    def _eval(overrides: Dict[str, Any]) -> float:
        return calculate_fcff_dcf(run_company_proforma(t_up, custom_assumptions=overrides))["value_per_share"]

    def _eval_wacc(w: float) -> Optional[float]:
        try:
            return calculate_fcff_dcf(run_company_proforma(t_up), wacc=w)["value_per_share"]
        except ValueError:
            return None

    gm_low, gm_high = _eval({"gross_margin": base_gm - gm_step}), _eval({"gross_margin": base_gm + gm_step})
    rev_low, rev_high = _eval({"revenue_growth_shift": -rev_step}), _eval({"revenue_growth_shift": rev_step})
    cap_low, cap_high = _eval({"capex_multiplier": 0.80}), _eval({"capex_multiplier": 1.20})
    wacc_high, wacc_low = _eval_wacc(base_wacc + 0.01), _eval_wacc(base_wacc - 0.01)
    wacc2_high, wacc2_low = _eval_wacc(base_wacc + 0.02), _eval_wacc(base_wacc - 0.02)

    return {
        "ticker": t_up,
        "base_vps": base_vps,
        "base_wacc": base_wacc,
        "drivers": {
            "gross_margin": {"low": gm_low, "high": gm_high, "span": round(gm_high - gm_low, 2), "step": gm_step},
            "revenue_growth_shift": {"low": rev_low, "high": rev_high, "span": round(rev_high - rev_low, 2), "step": rev_step},
            "capex_multiplier_0.8_1.2": {"low": cap_high, "high": cap_low, "span": round(cap_low - cap_high, 2)},
            "wacc_pm_100bps": {"low": wacc_high, "high": wacc_low, "span": round((wacc_low or 0.0) - (wacc_high or 0.0), 2)},
            "wacc_pm_200bps": {
                "low": wacc2_high,
                "high": wacc2_low,
                "span": round((wacc2_low - wacc2_high), 2) if (wacc2_low is not None and wacc2_high is not None) else None,
            },
        },
    }
