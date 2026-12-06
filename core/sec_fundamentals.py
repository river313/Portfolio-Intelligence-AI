"""
core/sec_fundamentals.py — Audited SEC EDGAR XBRL Extraction & Quality Screening

Adapted and repaired from IREN-research/Lab-19/legend_sec.py
(origin commit IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc).

Key Repairs & Extensions over Lab 19:
  1. Strict filing-date cutoff enforcement (filed <= as_of_cutoff) to prevent
     post-cutoff look-ahead leakage.
  2. Multi-tag merging across fiscal year ends (latest filed date takes precedence)
     so companies that switch XBRL tags across years (e.g., NVDA Revenue tag
     transition) do not truncate recent fiscal years.
  3. Extended fundamental metrics: Revenue/Net Income growth, Operating Margin,
     Net Margin, ROE, ROIC, Free Cash Flow, Debt/Leverage, Current Ratio,
     Interest Coverage, P/E, and EV/EBIT.
  4. Commercial-bank methodology guard (JPM): industrial ratios (Operating Margin,
     ROIC, Free Cash Flow, Current Ratio, Interest Coverage, EV/EBIT) are marked
     'not applicable (commercial bank)' rather than misapplied.
  5. Missing data remains 'not found' or 'not known' — never silently replaced by 0.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.models import CompanyFinancials
from core.universe import COMMON_AS_OF_DATE, UNIVERSE


ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "snapshots" / "sec"

METRIC_TAG_CANDIDATES: Dict[str, List[Tuple[str, bool, str]]] = {
    "Revenue": [
        ("RevenueFromContractWithCustomerExcludingAssessedTax", True, "USD"),
        ("Revenues", True, "USD"),
        ("SalesRevenueNet", True, "USD"),
    ],
    "OperatingIncome": [
        ("OperatingIncomeLoss", True, "USD"),
    ],
    "PretaxIncome": [
        ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", True, "USD"),
    ],
    "IncomeTax": [
        ("IncomeTaxExpenseBenefit", True, "USD"),
    ],
    "NetIncome": [
        ("NetIncomeLoss", True, "USD"),
    ],
    "OperatingCashFlow": [
        ("NetCashProvidedByUsedInOperatingActivities", True, "USD"),
    ],
    "CapEx": [
        ("PaymentsToAcquirePropertyPlantAndEquipment", True, "USD"),
        ("PaymentsToAcquireProductiveAssets", True, "USD"),
    ],
    "Depreciation": [
        ("DepreciationDepletionAndAmortization", True, "USD"),
        ("DepreciationAndAmortization", True, "USD"),
        ("Depreciation", True, "USD"),
    ],
    "InterestExpense": [
        ("InterestExpense", True, "USD"),
        ("InterestExpenseDebt", True, "USD"),
        ("InterestExpenseNonoperating", True, "USD"),
    ],
    "Cash": [
        ("CashAndCashEquivalentsAtCarryingValue", False, "USD"),
    ],
    "LongTermDebt": [
        ("LongTermDebt", False, "USD"),
        ("LongTermDebtNoncurrent", False, "USD"),
    ],
    "ShortTermDebt": [
        ("DebtCurrent", False, "USD"),
        ("ShortTermBorrowings", False, "USD"),
        ("CommercialPaper", False, "USD"),
    ],
    "Equity": [
        ("StockholdersEquity", False, "USD"),
    ],
    "Liabilities": [
        ("Liabilities", False, "USD"),
    ],
    "AssetsCurrent": [
        ("AssetsCurrent", False, "USD"),
    ],
    "LiabilitiesCurrent": [
        ("LiabilitiesCurrent", False, "USD"),
    ],
    "DilutedShares": [
        ("WeightedAverageNumberOfDilutedSharesOutstanding", True, "shares"),
    ],
}

METRIC_DEFINITIONS: Dict[str, str] = {
    "revenue_growth_yoy": "(Revenue_t / Revenue_{t-1}) - 1; requires strictly positive prior-year revenue.",
    "net_income_growth_yoy": "(NetIncome_t - NetIncome_{t-1}) / abs(NetIncome_{t-1}); flagged if prior-year NI <= 0.",
    "operating_margin": "OperatingIncome / Revenue (industrial/tech only; N/A for banks).",
    "net_margin": "NetIncome / Revenue.",
    "roe": "NetIncome / Year-End StockholdersEquity ('not known' if Equity <= 0).",
    "roic": "NOPAT / InvestedCapital, where NOPAT = OperatingIncome * (1 - effective_tax_rate) and InvestedCapital = TotalDebt + StockholdersEquity - Cash (industrial/tech only).",
    "free_cash_flow": "OperatingCashFlow - CapEx (industrial/tech only; 'not found' if CapEx absent).",
    "liabilities_to_equity": "TotalLiabilities / StockholdersEquity ('not known' if Equity <= 0).",
    "debt_to_equity": "TotalDebt / StockholdersEquity ('not known' if Equity <= 0 or debt unavailable).",
    "current_ratio": "AssetsCurrent / LiabilitiesCurrent (classified balance sheet only; N/A for banks).",
    "interest_coverage": "OperatingIncome / InterestExpense (industrial/tech only; 'not found' if standalone interest expense unreported).",
    "pe_ratio": "Actual Unadjusted Price / (NetIncome / DilutedShares); 'not meaningful' if EPS <= 0.",
    "ev_to_ebit": "(MarketCap + TotalDebt - Cash) / OperatingIncome; 'not meaningful' if EBIT <= 0, N/A for banks.",
}


def load_sec_company_facts(ticker: str) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """Load local SEC EDGAR XBRL companyfacts and submissions metadata."""
    t_up = ticker.strip().upper()
    meta = UNIVERSE.get(t_up)
    if not meta or not meta.cik:
        raise ValueError(f"Ticker '{t_up}' does not have an SEC CIK in the supported universe.")

    facts_path = SEC_DIR / f"CIK{meta.cik}.json"
    sub_path = SEC_DIR / f"submissions_CIK{meta.cik}.json"
    if not facts_path.exists():
        raise FileNotFoundError(f"Missing SEC snapshot {facts_path}. Run `python scripts/fetch_all_data.py`.")

    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    sub = json.loads(sub_path.read_text(encoding="utf-8")) if sub_path.exists() else {}
    return meta.cik, facts, sub


def _extract_merged_annual_facts(
    gaap_facts: Dict[str, Any],
    tag_candidates: List[Tuple[str, bool, str]],
    as_of_cutoff: str,
) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """
    Merge annual 10-K/20-F observations across candidate XBRL tags by fiscal year end.
    Enforces:
      - filed <= as_of_cutoff
      - form in ('10-K', '10-K/A', '20-F')
      - 350 <= (end - start).days <= 375 for duration facts
      - Latest filed date wins per end date; primary tag wins ties.
    """
    merged: Dict[str, Tuple[int, str, Dict[str, Any]]] = {}
    used_tags: List[str] = []

    for priority, (tag_name, is_duration, preferred_unit) in enumerate(tag_candidates):
        if tag_name not in gaap_facts:
            continue
        units = gaap_facts[tag_name].get("units", {})
        unit_key = preferred_unit if preferred_unit in units else (list(units.keys())[0] if units else None)
        if not unit_key:
            continue

        tag_contributed = False
        for item in units[unit_key]:
            form = item.get("form", "")
            filed = item.get("filed", "")
            end = item.get("end", "")
            if form not in ("10-K", "10-K/A", "20-F") or not end or not filed:
                continue
            if filed > as_of_cutoff or end > as_of_cutoff:
                continue

            if is_duration:
                start = item.get("start")
                if not start:
                    continue
                try:
                    days = (datetime.strptime(end, "%Y-%m-%d") - datetime.strptime(start, "%Y-%m-%d")).days
                except ValueError:
                    continue
                if not (350 <= days <= 375):
                    continue

            prev = merged.get(end)
            item_with_meta = dict(item)
            item_with_meta["_tag"] = tag_name
            item_with_meta["_unit"] = unit_key
            # Prefer latest filed date; break ties by higher-priority (lower index) tag
            if prev is None or (filed, -priority) > (prev[1], -prev[0]):
                merged[end] = (priority, filed, item_with_meta)
                tag_contributed = True

        if tag_contributed:
            used_tags.append(tag_name)

    facts_by_end = {end: entry[2] for end, entry in merged.items()}
    return used_tags, facts_by_end


def _get_latest_filing_info(sub: Dict[str, Any], as_of_cutoff: str) -> Dict[str, str]:
    recent = sub.get("filings", {}).get("recent", {})
    for form, fdate, rdate, acc, doc in zip(
        recent.get("form", []),
        recent.get("filingDate", []),
        recent.get("reportDate", []),
        recent.get("accessionNumber", []),
        recent.get("primaryDocument", []),
    ):
        if form in ("10-K", "10-K/A", "20-F") and fdate <= as_of_cutoff:
            return {"form": form, "filing_date": fdate, "report_date": rdate, "accession": acc, "doc": doc}
    return {"form": "unknown", "filing_date": "unknown", "report_date": "unknown", "accession": "", "doc": ""}


def extract_company_financials(
    ticker: str,
    market_price: Optional[float] = None,
    as_of_cutoff: str = COMMON_AS_OF_DATE,
) -> CompanyFinancials:
    """
    Extract up to 5 audited fiscal years of SEC XBRL metrics & ratios for a supported equity.
    Enforces bank vs. industrial applicability rules and never fabricates missing values.
    """
    t_up = ticker.strip().upper()
    cik, facts_data, sub = load_sec_company_facts(t_up)
    gaap = facts_data.get("facts", {}).get("us-gaap", {})
    entity_name = facts_data.get("entityName", t_up)
    is_bank = t_up == "JPM"
    latest_filing = _get_latest_filing_info(sub, as_of_cutoff)

    tags_used: Dict[str, str] = {}
    metric_facts: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for metric_name, candidates in METRIC_TAG_CANDIDATES.items():
        used, facts_map = _extract_merged_annual_facts(gaap, candidates, as_of_cutoff)
        tags_used[metric_name] = ", ".join(used) if used else "not found"
        metric_facts[metric_name] = facts_map

    # Anchor fiscal year ends on NetIncome & Revenue intersection where available
    ni_ends = set(metric_facts["NetIncome"].keys())
    rev_ends = set(metric_facts["Revenue"].keys())
    anchor_ends = sorted(ni_ends & rev_ends) if (ni_ends & rev_ends) else sorted(ni_ends or rev_ends)
    fy_ends = anchor_ends[-5:] if len(anchor_ends) >= 5 else anchor_ends

    data_notes: List[str] = []
    if len(fy_ends) < 5:
        data_notes.append(
            f"Only {len(fy_ends)} US-GAAP annual fiscal year(s) found <= {as_of_cutoff} "
            f"(e.g., IREN transitioned from IFRS Form 20-F to US GAAP Form 10-K)."
        )
    if is_bank:
        data_notes.append(
            "Commercial bank (JPM): Operating Margin, ROIC, Free Cash Flow, Current Ratio, "
            "Interest Coverage, and EV/EBIT are marked 'not applicable (commercial bank)'."
        )

    rows: List[Dict[str, Any]] = []
    prev_rev: Optional[float] = None
    prev_ni: Optional[float] = None

    for end_date in fy_ends:
        def _val(m: str) -> Optional[float]:
            it = metric_facts[m].get(end_date)
            return float(it["val"]) if it and it.get("val") is not None else None

        rev = _val("Revenue")
        ebit = _val("OperatingIncome")
        pretax = _val("PretaxIncome")
        tax = _val("IncomeTax")
        ni = _val("NetIncome")
        ocf = _val("OperatingCashFlow")
        capex = _val("CapEx")
        depr = _val("Depreciation")
        int_exp = _val("InterestExpense")
        cash = _val("Cash")
        lt_debt = _val("LongTermDebt")
        st_debt = _val("ShortTermDebt")
        eq = _val("Equity")
        liab = _val("Liabilities")
        ca = _val("AssetsCurrent")
        cl = _val("LiabilitiesCurrent")
        dil_shares = _val("DilutedShares")

        # Total debt from reported debt tags (do not invent 0 if neither tag exists)
        if lt_debt is not None or st_debt is not None:
            total_debt: Any = (lt_debt or 0.0) + (st_debt or 0.0)
        else:
            total_debt = "not found"

        # Growth rates
        rev_growth: Any = "not known"
        if rev is not None and prev_rev is not None and prev_rev > 0:
            rev_growth = (rev / prev_rev) - 1.0

        ni_growth: Any = "not known"
        if ni is not None and prev_ni is not None and prev_ni > 0:
            ni_growth = (ni - prev_ni) / abs(prev_ni)

        # Margins & returns
        op_margin: Any = "not applicable (commercial bank)" if is_bank else (
            (ebit / rev) if (ebit is not None and rev and rev > 0) else "not found"
        )
        net_margin: Any = (ni / rev) if (ni is not None and rev and rev > 0) else "not found"
        roe: Any = (ni / eq) if (ni is not None and eq is not None and eq > 0) else "not known"

        # Free Cash Flow / Owner Earnings
        if is_bank:
            fcf: Any = "not applicable (commercial bank)"
        elif ocf is not None and capex is not None:
            fcf = ocf - capex
        else:
            fcf = "not found"

        # ROIC (industrial/tech only)
        if is_bank:
            roic: Any = "not applicable (commercial bank)"
        elif ebit is not None and eq is not None and isinstance(total_debt, float) and cash is not None:
            eff_tax = 0.21
            if pretax is not None and pretax > 0 and tax is not None and tax >= 0:
                eff_tax = min(0.35, max(0.0, tax / pretax))
            invested_cap = total_debt + eq - cash
            roic = (ebit * (1.0 - eff_tax)) / invested_cap if invested_cap > 0 else "not known"
        else:
            roic = "not known"

        # Solvency & liquidity
        le_ratio: Any = round(liab / eq, 2) if (liab is not None and eq is not None and eq > 0) else "not known"
        de_ratio: Any = (
            round(total_debt / eq, 2)
            if (isinstance(total_debt, float) and eq is not None and eq > 0)
            else "not known"
        )
        if is_bank:
            cr_ratio: Any = "not applicable (commercial bank)"
            int_cov: Any = "not applicable (commercial bank)"
        else:
            cr_ratio = round(ca / cl, 2) if (ca is not None and cl is not None and cl > 0) else "not found"
            int_cov = round(ebit / int_exp, 2) if (ebit is not None and int_exp is not None and int_exp > 0) else "not found"

        # Multiples (only on latest year or where price supplied)
        pe_ratio: Any = "not known"
        ev_ebit: Any = "not applicable (commercial bank)" if is_bank else "not known"
        if market_price is not None and end_date == fy_ends[-1]:
            if ni is not None and dil_shares is not None and dil_shares > 0:
                eps = ni / dil_shares
                pe_ratio = round(market_price / eps, 2) if eps > 0 else "not meaningful (EPS <= 0)"
            if not is_bank and ebit is not None and dil_shares is not None and isinstance(total_debt, float) and cash is not None:
                mkt_cap = market_price * dil_shares
                ev = mkt_cap + total_debt - cash
                ev_ebit = round(ev / ebit, 2) if ebit > 0 else "not meaningful (EBIT <= 0)"

        rows.append({
            "fiscal_year_end": end_date,
            "filed_date": metric_facts["NetIncome"].get(end_date, {}).get("filed", "unknown"),
            "revenue": rev,
            "revenue_growth_yoy": rev_growth,
            "operating_income": ebit if not is_bank else "not applicable (commercial bank)",
            "operating_margin": op_margin,
            "net_income": ni,
            "net_income_growth_yoy": ni_growth,
            "net_margin": net_margin,
            "operating_cash_flow": ocf,
            "capex": capex if not is_bank else "not applicable (commercial bank)",
            "owner_earnings": fcf,
            "free_cash_flow": fcf,
            "depreciation": depr,
            "cash": cash,
            "total_debt": total_debt,
            "equity": eq,
            "liabilities": liab,
            "assets_current": ca if not is_bank else "not applicable (commercial bank)",
            "liabilities_current": cl if not is_bank else "not applicable (commercial bank)",
            "diluted_shares": dil_shares,
            "roe": roe,
            "roic": roic,
            "current_ratio": cr_ratio,
            "liabilities_equity": le_ratio,
            "debt_to_equity": de_ratio,
            "interest_coverage": int_cov,
            "pe_ratio": pe_ratio,
            "ev_to_ebit": ev_ebit,
        })

        prev_rev = rev
        prev_ni = ni

    return CompanyFinancials(
        ticker=t_up,
        cik=cik,
        entity_name=entity_name,
        accounting_standard="US-GAAP (SEC Form 10-K)",
        latest_filing_form=latest_filing["form"],
        latest_filing_date=latest_filing["filing_date"],
        latest_fiscal_year_end=fy_ends[-1] if fy_ends else "unknown",
        rows=rows,
        source_tags=tags_used,
        data_notes=data_notes,
    )


def evaluate_buffett_checks(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Warren Buffett's 3 quality checks (ROE >= 15% all 5 yrs, OE > 0 all 5 yrs, OE FY5 > FY1)."""
    if len(rows) < 5:
        msg = f"Fewer than 5 US-GAAP fiscal years available ({len(rows)} found)."
        return {
            "check1": {"name": "ROE >= 15% every year", "status": "NOT KNOWN", "details": msg},
            "check2": {"name": "Owner earnings positive every year", "status": "NOT KNOWN", "details": msg},
            "check3": {"name": "Owner earnings growth (FY5 > FY1)", "status": "NOT KNOWN", "details": msg},
            "passed_count": 0,
            "total_checks": 3,
            "verdict": "WATCHLIST / INCOMPLETE HISTORY",
        }

    roe_vals = [r["roe"] for r in rows]
    if any(not isinstance(r, (int, float)) for r in roe_vals):
        c1_status, c1_det = "NOT KNOWN", "Missing ROE in one or more years."
    elif all(r >= 0.15 for r in roe_vals):
        c1_status = "PASS"
        c1_det = "ROE >= 15% in all 5 years: " + ", ".join(f"{r*100:.1f}%" for r in roe_vals)
    else:
        c1_status = "FAIL"
        failed = [f"{rows[i]['fiscal_year_end']} ({r*100:.1f}%)" for i, r in enumerate(roe_vals) if r < 0.15]
        c1_det = f"ROE < 15% in: {', '.join(failed)}."

    oe_vals = [r["owner_earnings"] for r in rows]
    if any(not isinstance(x, (int, float)) for x in oe_vals):
        c2_status, c2_det = "NOT KNOWN", "Owner earnings unavailable (CapEx/OCF missing or N/A)."
        c3_status, c3_det = "NOT KNOWN", "Owner earnings growth unavailable."
    else:
        if all(x > 0 for x in oe_vals):
            c2_status = "PASS"
            c2_det = "Positive owner earnings in all 5 years."
        else:
            c2_status = "FAIL"
            c2_det = "Non-positive owner earnings in at least one fiscal year."

        if oe_vals[-1] > oe_vals[0]:
            c3_status = "PASS"
            c3_det = f"Owner earnings expanded from ${oe_vals[0]/1e6:,.0f}M to ${oe_vals[-1]/1e6:,.0f}M."
        else:
            c3_status = "FAIL"
            c3_det = f"Owner earnings contracted from ${oe_vals[0]/1e6:,.0f}M to ${oe_vals[-1]/1e6:,.0f}M."

    passed = sum(1 for s in (c1_status, c2_status, c3_status) if s == "PASS")
    verdict = "OWN THE BUSINESS" if passed == 3 else ("REJECT / DEFICIENT" if "FAIL" in (c1_status, c2_status, c3_status) else "WATCHLIST")
    return {
        "check1": {"name": "ROE >= 15% every year", "status": c1_status, "details": c1_det},
        "check2": {"name": "Owner earnings positive every year", "status": c2_status, "details": c2_det},
        "check3": {"name": "Owner earnings growth (FY5 > FY1)", "status": c3_status, "details": c3_det},
        "passed_count": passed,
        "total_checks": 3,
        "verdict": verdict,
    }


def evaluate_graham_checks(rows: List[Dict[str, Any]], current_ratio_threshold: float = 2.0) -> Dict[str, Any]:
    """Benjamin Graham's 3 defensive checks (CR >= threshold latest yr, NI > 0 all 5 yrs, NI FY5 > FY1)."""
    if not rows:
        return {
            "check1": {"name": f"Current ratio >= {current_ratio_threshold:.1f}", "status": "NOT KNOWN", "details": "No rows."},
            "check2": {"name": "Net income positive every year", "status": "NOT KNOWN", "details": "No rows."},
            "check3": {"name": "Net income growth (FY5 > FY1)", "status": "NOT KNOWN", "details": "No rows."},
            "passed_count": 0,
            "total_checks": 3,
            "verdict": "WATCHLIST / INCOMPLETE HISTORY",
            "threshold_used": current_ratio_threshold,
        }

    latest_cr = rows[-1]["current_ratio"]
    if not isinstance(latest_cr, (int, float)):
        c1_status, c1_det = "NOT KNOWN", f"Current ratio unavailable ({latest_cr})."
    elif latest_cr >= current_ratio_threshold:
        c1_status, c1_det = "PASS", f"Current ratio {latest_cr:.2f} >= {current_ratio_threshold:.1f}."
    else:
        c1_status, c1_det = "FAIL", f"Current ratio {latest_cr:.2f} < {current_ratio_threshold:.1f}."

    if len(rows) < 5:
        msg = f"Fewer than 5 US-GAAP fiscal years available ({len(rows)} found)."
        c2_status, c2_det = "NOT KNOWN", msg
        c3_status, c3_det = "NOT KNOWN", msg
    else:
        ni_vals = [r["net_income"] for r in rows]
        if any(not isinstance(x, (int, float)) for x in ni_vals):
            c2_status, c2_det = "NOT KNOWN", "Net income missing."
            c3_status, c3_det = "NOT KNOWN", "Net income missing."
        else:
            if all(x > 0 for x in ni_vals):
                c2_status, c2_det = "PASS", "Net income positive in all 5 years."
            else:
                c2_status, c2_det = "FAIL", "Net income non-positive in at least one year."
            if ni_vals[-1] > ni_vals[0]:
                c3_status, c3_det = "PASS", f"Net income grew from ${ni_vals[0]/1e6:,.0f}M to ${ni_vals[-1]/1e6:,.0f}M."
            else:
                c3_status, c3_det = "FAIL", f"Net income declined from ${ni_vals[0]/1e6:,.0f}M to ${ni_vals[-1]/1e6:,.0f}M."

    passed = sum(1 for s in (c1_status, c2_status, c3_status) if s == "PASS")
    verdict = "DEFENSIVE BUY" if passed == 3 else ("ENTERPRISING / WATCH" if passed == 2 else "REJECT / DEFICIENT")
    return {
        "check1": {"name": f"Current ratio >= {current_ratio_threshold:.1f} (latest year)", "status": c1_status, "details": c1_det, "value": latest_cr},
        "check2": {"name": "Net income positive every year", "status": c2_status, "details": c2_det},
        "check3": {"name": "Net income growth (FY5 > FY1)", "status": c3_status, "details": c3_det},
        "passed_count": passed,
        "total_checks": 3,
        "verdict": verdict,
        "threshold_used": current_ratio_threshold,
    }


def evaluate_burry_checks(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Michael Burry's 2 forensic checks (OCF >= NI all 5 yrs, Liabilities <= 2 * Equity latest yr)."""
    if not rows:
        return {
            "check1": {"name": "Operating cash flow >= net income every year", "status": "NOT KNOWN", "details": "No rows."},
            "check2": {"name": "Liabilities <= 2 x equity (latest year)", "status": "NOT KNOWN", "details": "No rows."},
            "passed_count": 0,
            "total_checks": 2,
            "verdict": "WATCHLIST / INCOMPLETE HISTORY",
        }

    if len(rows) < 5:
        c1_status = "NOT KNOWN"
        c1_det = f"Fewer than 5 US-GAAP fiscal years available ({len(rows)} found)."
    else:
        ocfs = [r["operating_cash_flow"] for r in rows]
        nis = [r["net_income"] for r in rows]
        if any(not isinstance(x, (int, float)) for x in ocfs + nis):
            c1_status, c1_det = "NOT KNOWN", "OCF or Net Income missing."
        elif all(o >= n for o, n in zip(ocfs, nis)):
            c1_status, c1_det = "PASS", "OCF >= Net Income in all 5 years."
        else:
            fails = [rows[i]["fiscal_year_end"] for i, (o, n) in enumerate(zip(ocfs, nis)) if o < n]
            c1_status, c1_det = "FAIL", f"OCF < Net Income in: {', '.join(fails)}."

    latest_le = rows[-1]["liabilities_equity"]
    if not isinstance(latest_le, (int, float)):
        c2_status, c2_det = "NOT KNOWN", f"Liabilities/Equity unavailable ({latest_le})."
    elif latest_le <= 2.0:
        c2_status, c2_det = "PASS", f"Latest Liabilities/Equity = {latest_le:.2f} <= 2.0."
    else:
        c2_status, c2_det = "FAIL", f"Latest Liabilities/Equity = {latest_le:.2f} > 2.0."

    passed = sum(1 for s in (c1_status, c2_status) if s == "PASS")
    verdict = "VALUE LONG" if passed == 2 else ("NEUTRAL / CAUTION" if passed == 1 else "SHORT CANDIDATE / AVOID")
    return {
        "check1": {"name": "Operating cash flow >= net income every year", "status": c1_status, "details": c1_det},
        "check2": {"name": "Liabilities <= 2 x equity (latest year)", "status": c2_status, "details": c2_det, "value": latest_le},
        "passed_count": passed,
        "total_checks": 2,
        "verdict": verdict,
    }


def get_canonical_numbers(rows: List[Dict[str, Any]]) -> Set[str]:
    """Canonical valid number strings from SEC rows (reused from Lab 19 anti-hallucination check)."""
    valid: Set[str] = {"15", "15.0", "15%", "15.0%", "0", "0.0", "5", "3", "1", "2", "2.0", "1.0", "2x", "2.0x"}
    for r in rows:
        end_date = r["fiscal_year_end"]
        valid.add(end_date)
        valid.add(end_date.split("-")[0])
        for key in ("revenue", "operating_income", "net_income", "operating_cash_flow", "capex", "equity", "liabilities", "owner_earnings", "cash", "total_debt"):
            v = r.get(key)
            if isinstance(v, (int, float)):
                valid.add(str(int(v)))
                m_val = round(v / 1e6)
                valid.update({str(m_val), f"{m_val:,}", f"${m_val:,}", f"${m_val:,}M", f"${m_val}M", f"{v/1e6:.1f}", f"{v/1e9:.1f}", f"{v/1e9:.2f}", f"${v/1e9:.1f}B", f"${v/1e9:.2f}B"})
        for pct_k in ("roe", "roic", "operating_margin", "net_margin", "revenue_growth_yoy"):
            pv = r.get(pct_k)
            if isinstance(pv, (int, float)):
                valid.update({f"{pv*100:.1f}", f"{pv*100:.2f}", f"{pv*100:.1f}%", f"{pv*100:.2f}%"})
        for rat_k in ("current_ratio", "liabilities_equity", "debt_to_equity", "pe_ratio", "ev_to_ebit"):
            rv = r.get(rat_k)
            if isinstance(rv, (int, float)):
                valid.update({f"{rv:.2f}", f"{rv:.1f}"})
    return valid


def detect_unsupported_numbers(text: str, canonical_set: Set[str]) -> List[Dict[str, Any]]:
    """Flag numeric tokens in text not supported by Python-verified canonical numbers."""
    unsupported = []
    pct_pat = re.compile(r"\b\d+(?:\.\d+)?%")
    curr_pat = re.compile(r"\$[\d,]+(?:\.\d+)?(?:[MBmb])?")
    num_pat = re.compile(r"(?<![A-Za-z0-9_#\-\/])(?:\b\d{1,3}(?:,\d{3})+(?:\.\d+)?|\b\d+\.\d+)(?![A-Za-z0-9_%])")

    for line_num, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("```", "http://", "https://", "<!--")):
            continue
        scanned = stripped.lstrip("#").strip()
        tokens, spans = [], []
        for m in pct_pat.finditer(scanned):
            tokens.append(m.group(0))
            spans.append((m.start(), m.end()))
        for m in curr_pat.finditer(scanned):
            tokens.append(m.group(0))
            spans.append((m.start(), m.end()))
        for m in num_pat.finditer(scanned):
            if not any(s <= m.start() and m.end() <= e for s, e in spans):
                tokens.append(m.group(0))
        for tok in tokens:
            base = tok.strip().replace("$", "").replace("%", "").replace("M", "").replace("B", "").replace(",", "")
            if base in {"10", "1", "2", "3", "4", "5", "0"}:
                continue
            if tok.strip() not in canonical_set and base not in canonical_set:
                unsupported.append({"line": line_num, "token": tok, "context": stripped})
    return unsupported
