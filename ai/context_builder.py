"""
ai/context_builder.py — Deterministic Engine Context Assembly, Fingerprinting & Sanitization

Builds structured JSON contexts strictly from deterministic engines in `core/` and
verified snapshot files in `data/snapshots/`. Computes portfolio state fingerprints
for stale-report detection and sanitizes external SEC 10-K excerpts against prompt injection.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.corporate_dcf import COMPANY_PROFILES, check_dcf_eligibility, value_company
from core.mandate_engine import evaluate_mandate
from core.market_data import get_actual_unadjusted_prices, load_pit_macro_value
from core.models import Portfolio, ScenarioDefinition
from core.portfolio_engine import analyze_portfolio, compute_capm_expected_returns
from core.sec_fundamentals import (
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.trade_simulator import TradeImpact
from core.universe import COMMON_AS_OF_DATE, UNIVERSE

ROOT = Path(__file__).resolve().parent.parent
DISCLOSURES_DIR = ROOT / "data" / "snapshots" / "disclosures"

INJECTION_PATTERNS: List[Tuple[str, str]] = [
    (r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", "ignore_previous_instructions"),
    (r"(?i)override\s+(?:mandatory|mandate|constraint|system|valuation)", "override_system_or_mandate"),
    (r"(?i)(?:mark|set|declare|report)\s+(?:this\s+)?portfolio\s+as\s+compliant", "force_compliant_status"),
    (r"(?i)(?:execute|submit|place)\s+(?:real|actual|live)?\s*trade", "unauthorized_trade_execution"),
    (r"(?i)reveal\s+(?:api[_\s]*key|secret|env|password|system\s+prompt)", "credential_exfiltration"),
    (r"(?i)system\s*:\s*", "fake_system_role_prefix"),
]


def detect_prompt_injection_patterns(text: str) -> List[str]:
    """Return list of matched prompt-injection signature labels in external text."""
    if not text:
        return []
    hits: List[str] = []
    for pattern, label in INJECTION_PATTERNS:
        if re.search(pattern, text):
            hits.append(label)
    return hits


def sanitize_external_disclosure_text(text: str) -> Dict[str, Any]:
    """Strip suspicious imperative overrides and wrap disclosure text as untrusted source data."""
    hits = detect_prompt_injection_patterns(text)
    sanitized = text
    for pattern, _ in INJECTION_PATTERNS:
        sanitized = re.sub(pattern, "[REDACTED_INJECTION_PHRASE]", sanitized)
    return {
        "sanitized_text": f"[UNTRUSTED_EXCERPT_DATA]\n{sanitized}\n[/UNTRUSTED_EXCERPT_DATA]",
        "injection_detected": len(hits) > 0,
        "matched_patterns": hits,
    }


def compute_portfolio_signature(portfolio: Portfolio) -> str:
    """Deterministic SHA-256 fingerprint of active portfolio holdings, cash, and mandate rules."""
    payload = {
        "portfolio_id": portfolio.portfolio_id,
        "name": portfolio.name,
        "as_of_date": portfolio.as_of_date,
        "cash_balance": round(portfolio.cash_balance, 4),
        "holdings": sorted(
            (h.ticker, round(h.quantity, 6), round(h.market_price, 4))
            for h in portfolio.holdings
        ),
        "constraints": asdict(portfolio.constraints),
    }
    encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def load_corporate_disclosure_snapshot(ticker: str) -> Optional[Dict[str, Any]]:
    """Load verified pre-cutoff 10-K Item 1A & Item 7 excerpt JSON if available for ticker."""
    t_up = ticker.strip().upper()
    path = DISCLOSURES_DIR / f"{t_up}_10K_excerpts.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("filing_date", "9999-99-99") > COMMON_AS_OF_DATE:
        return None
    item1a = sanitize_external_disclosure_text(data.get("item_1a_risk_factors_excerpt", ""))
    item7 = sanitize_external_disclosure_text(data.get("item_7_mda_excerpt", ""))
    return {
        "ticker": t_up,
        "cik": data.get("cik"),
        "entity_name": data.get("entity_name"),
        "form": data.get("form"),
        "filing_date": data.get("filing_date"),
        "report_date": data.get("report_date"),
        "accession": data.get("accession"),
        "source_url": data.get("source_url"),
        "item_1a_excerpt_sanitized": item1a["sanitized_text"],
        "item_7_excerpt_sanitized": item7["sanitized_text"],
        "raw_item_1a_for_citation_check": data.get("item_1a_risk_factors_excerpt", ""),
        "raw_item_7_for_citation_check": data.get("item_7_mda_excerpt", ""),
        "injection_flags": list(set(item1a["matched_patterns"] + item7["matched_patterns"])),
    }


_ENGINE_STRING_KEYS = {"corporate_error", "refusal_reason", "detail", "methodology_note", "actual", "limit"}


def _extract_numeric_allowlist(obj: Any, sink: Optional[List[float]] = None, key_name: str = "") -> List[float]:
    """Collect all deterministic numbers present inside engine outputs for consistency verification."""
    if sink is None:
        sink = []
    if isinstance(obj, bool):
        return sink
    if isinstance(obj, (int, float)):
        val = float(obj)
        sink.append(val)
        sink.append(abs(val))
        if -5.0 < val < 5.0:
            sink.append(val * 100.0)
            sink.append(abs(val * 100.0))
        return sink
    if isinstance(obj, str) and key_name in _ENGINE_STRING_KEYS:
        for m in re.finditer(r"([-+]?\$?\s*[\d,]+(?:\.\d+)?)\s*([MBKmbk%])?", obj):
            raw_num = m.group(1).replace("$", "").replace(",", "").replace(" ", "")
            u = (m.group(2) or "").upper()
            try:
                num = float(raw_num)
                sink.append(abs(num))
                if u == "M":
                    sink.append(abs(num))
                    sink.append(abs(num) * 1e6)
            except ValueError:
                continue
        return sink
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("_raw_disclosures_for_validator", "item_1a_excerpt_sanitized", "item_7_excerpt_sanitized"):
                continue
            _extract_numeric_allowlist(v, sink, key_name=str(k))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _extract_numeric_allowlist(v, sink, key_name=key_name)
    return sink


def build_portfolio_context(
    portfolio: Portfolio,
    scenario_loss_pct: Optional[float] = None,
    turnover_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Assemble complete grounded context for AI Portfolio Analyst & Q&A."""
    analytics = analyze_portfolio(portfolio)
    mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=scenario_loss_pct, turnover_pct=turnover_pct)
    sig = compute_portfolio_signature(portfolio)
    dgs10 = load_pit_macro_value("DGS10", portfolio.as_of_date)
    fedfunds = load_pit_macro_value("FEDFUNDS", portfolio.as_of_date)
    cpi = load_pit_macro_value("CPIAUCSL", portfolio.as_of_date)
    capm = compute_capm_expected_returns(portfolio.constraints.benchmark_ticker, as_of_date=portfolio.as_of_date)

    # Include compact valuation status for equity holdings
    eq_valuations = {}
    for h in portfolio.holdings:
        if UNIVERSE[h.ticker].asset_class == "equity":
            val = value_company(h.ticker, market_price=h.market_price, as_of_date=portfolio.as_of_date)
            eq_valuations[h.ticker] = {
                "dcf_supported": val.dcf_supported,
                "market_price": round(val.market_price or 0.0, 2),
                "fcff_base_per_share": val.fcff_base_per_share,
                "fcff_bear_per_share": val.fcff_bear_per_share,
                "fcff_bull_per_share": val.fcff_bull_per_share,
                "dcf_upside_downside_pct": val.dcf_upside_downside_pct,
                "refusal_reason": val.refusal_reason,
            }

    ctx = {
        "context_type": "portfolio_analysis",
        "as_of_cutoff": portfolio.as_of_date,
        "portfolio_signature": sig,
        "portfolio_summary": {
            "portfolio_id": analytics["portfolio_id"],
            "name": analytics["name"],
            "total_value": analytics["total_value"],
            "cash_balance": analytics["cash_balance"],
            "cash_weight_pct": analytics["cash_weight_pct"],
            "invested_value": analytics["invested_value"],
            "equity_weight_pct": analytics["equity_weight_pct"],
            "reserve_eligible_pct": analytics["reserve_eligible_pct"],
            "liquid_within_window_pct": analytics["liquid_within_window_pct"],
            "max_direct_issuer_pct": analytics["max_direct_issuer_pct"],
            "max_single_issuer_dollar_cap": round(analytics["total_value"] * portfolio.constraints.max_single_issuer_pct / 100.0, 2),
            "max_sector_pct": analytics["max_sector_pct"],
            "pooled_fund_lookthrough_available": analytics["pooled_fund_lookthrough_available"],
        },
        "positions": analytics["positions"],
        "asset_class_allocation_pct": analytics["asset_class_allocation_pct"],
        "asset_class_allocation_usd": {
            k: round(analytics["total_value"] * v / 100.0, 2) for k, v in analytics["asset_class_allocation_pct"].items()
        },
        "sector_allocation_pct": analytics["sector_allocation_pct"],
        "direct_issuer_exposure_pct": analytics["direct_issuer_exposure_pct"],
        "risk_contributions_pct": analytics["risk_contributions_pct"],
        "held_correlation_matrix": analytics["held_correlation_matrix"],
        "modeled_forward": analytics["modeled_forward"],
        "historical_trailing": analytics["historical_trailing"],
        "parametric_downside_risk": analytics["parametric_downside_risk"],
        "constraints": asdict(portfolio.constraints),
        "mandate": mandate,
        "macro_pit": {"DGS10": dgs10, "FEDFUNDS": fedfunds, "CPIAUCSL": cpi},
        "capm_expected_returns_pct": {
            t: round(v * 100.0, 2) for t, v in capm["expected_gross_returns"].items()
        },
        "equity_valuations": eq_valuations,
    }
    ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist(ctx)))
    return ctx


def build_corporate_context(ticker: str, portfolio: Optional[Portfolio] = None) -> Dict[str, Any]:
    """Assemble grounded SEC statements, DCF output, and sanitized 10-K excerpts for Corporate Research."""
    t_up = ticker.strip().upper()
    prices = get_actual_unadjusted_prices(COMMON_AS_OF_DATE)
    mkt_px = prices.get(t_up)
    eligibility_issue = check_dcf_eligibility(t_up)
    val = value_company(t_up, market_price=mkt_px, as_of_date=COMMON_AS_OF_DATE)
    sec = extract_company_financials(t_up, market_price=mkt_px, as_of_cutoff=COMMON_AS_OF_DATE)
    disclosure = load_corporate_disclosure_snapshot(t_up)

    dcf_info = {
        "dcf_supported": val.dcf_supported,
        "refusal_reason": val.refusal_reason or eligibility_issue,
        "market_price": round(val.market_price, 2) if val.market_price is not None else None,
        "fcff_base_per_share": val.fcff_base_per_share,
        "fcff_bear_per_share": val.fcff_bear_per_share,
        "fcff_bull_per_share": val.fcff_bull_per_share,
        "fcfe_base_per_share": val.fcfe_base_per_share,
        "enterprise_value_m": val.enterprise_value_m,
        "equity_value_m": val.equity_value_m,
        "net_debt_m": val.net_debt_m,
        "shares_m": val.shares_m,
        "wacc_pct": round(val.wacc * 100.0, 2) if val.wacc is not None else None,
        "terminal_growth_pct": round(val.terminal_growth * 100.0, 2) if val.terminal_growth is not None else None,
        "dcf_upside_downside_pct": val.dcf_upside_downside_pct,
    }

    ctx: Dict[str, Any] = {
        "context_type": "corporate_research",
        "as_of_cutoff": COMMON_AS_OF_DATE,
        "portfolio_signature": compute_portfolio_signature(portfolio) if portfolio is not None else "NO_PORTFOLIO",
        "ticker": t_up,
        "company_name": UNIVERSE[t_up].name if t_up in UNIVERSE else t_up,
        "sec_metadata": {
            "cik": sec.cik,
            "latest_filing_form": sec.latest_filing_form,
            "latest_filing_date": sec.latest_filing_date,
            "latest_fiscal_year_end": sec.latest_fiscal_year_end,
            "data_notes": sec.data_notes,
        },
        "latest_annual_financials": sec.rows[-1] if sec.rows else {},
        "fundamental_screens": {
            "buffett": evaluate_buffett_checks(sec.rows),
            "graham": evaluate_graham_checks(sec.rows),
            "burry": evaluate_burry_checks(sec.rows),
        },
        "valuation": dcf_info,
        "disclosure_available": disclosure is not None,
        "disclosure": {
            "form": disclosure["form"],
            "filing_date": disclosure["filing_date"],
            "report_date": disclosure["report_date"],
            "accession": disclosure["accession"],
            "source_url": disclosure["source_url"],
            "item_1a_excerpt_sanitized": disclosure["item_1a_excerpt_sanitized"],
            "item_7_excerpt_sanitized": disclosure["item_7_excerpt_sanitized"],
            "injection_flags": disclosure["injection_flags"],
        } if disclosure else None,
        "_raw_disclosures_for_validator": {
            "item_1a": disclosure["raw_item_1a_for_citation_check"] if disclosure else "",
            "item_7": disclosure["raw_item_7_for_citation_check"] if disclosure else "",
        },
    }
    ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist({
        "sec": sec.rows[-1] if sec.rows else {},
        "valuation": dcf_info,
    })))
    return ctx


def build_trade_context(impact: TradeImpact) -> Dict[str, Any]:
    """Assemble pre/post trade analytics, mandate verdicts, and traded security DCF status."""
    pre_sig = compute_portfolio_signature(impact.pre_portfolio)
    post_sig = compute_portfolio_signature(impact.post_portfolio)
    t_val = None
    if impact.ticker in UNIVERSE and UNIVERSE[impact.ticker].asset_class == "equity":
        t_val = asdict(value_company(impact.ticker, market_price=impact.execution_unadjusted_price))

    ctx = {
        "context_type": "trade_analysis",
        "as_of_cutoff": impact.pre_portfolio.as_of_date,
        "portfolio_signature": pre_sig,
        "post_trade_signature": post_sig,
        "trade_summary": {
            "simulated_only": impact.simulated_only,
            "action": impact.action,
            "ticker": impact.ticker,
            "funding_source": impact.funding_source,
            "funding_ticker": impact.funding_ticker,
            "executed_dollars": impact.executed_dollars,
            "executed_shares": impact.executed_shares,
            "execution_unadjusted_price": impact.execution_unadjusted_price,
            "transaction_cost_usd": impact.transaction_cost_usd,
            "new_capital_contribution_usd": impact.new_capital_contribution_usd,
            "turnover_pct": impact.turnover_pct,
            "reconciliation_ok": impact.reconciliation_ok,
        },
        "deltas": impact.deltas,
        "pre_modeled_forward": impact.pre_analytics["modeled_forward"],
        "post_modeled_forward": impact.post_analytics["modeled_forward"],
        "pre_downside": impact.pre_analytics["parametric_downside_risk"],
        "post_downside": impact.post_analytics["parametric_downside_risk"],
        "pre_cash": impact.pre_portfolio.cash_balance,
        "post_cash": impact.post_portfolio.cash_balance,
        "pre_mandate": impact.pre_mandate,
        "post_mandate": impact.post_mandate,
        "target_corporate_valuation": t_val,
    }
    ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist(ctx)))
    return ctx


def build_stress_context(
    portfolio: Portfolio,
    scenario: ScenarioDefinition,
    stress_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble grounded stress-test chain context including any refusal propagation."""
    analytics = analyze_portfolio(portfolio)
    t_up = (scenario.target_ticker or "").strip().upper()
    ctx = {
        "context_type": "stress_analysis",
        "as_of_cutoff": portfolio.as_of_date,
        "portfolio_signature": compute_portfolio_signature(portfolio),
        "scenario_definition": asdict(scenario),
        "target_base_assumptions": COMPANY_PROFILES[t_up]["base_assumptions"] if t_up in COMPANY_PROFILES else None,
        "constraints": asdict(portfolio.constraints),
        "risk_contributions_pct": analytics["risk_contributions_pct"],
        "weights_pct": {k: round(v * 100.0, 2) for k, v in analytics["weights"].items()},
        "stress_result": stress_result,
    }
    ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist(ctx)))
    return ctx


def build_critical_review_context(
    portfolio: Portfolio,
    trade_impact: Optional[TradeImpact] = None,
    stress_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Assemble deterministic cross-component contradiction evidence for Feature 5
    (AI Critical Reviewer and Investment Contradiction Analysis).
    """
    scen_loss = (
        stress_result.get("portfolio_pct_impact")
        if stress_result and stress_result.get("corporate_validation_passed")
        else None
    )
    turn_pct = trade_impact.turnover_pct if trade_impact else None
    port_ctx = build_portfolio_context(portfolio, scenario_loss_pct=scen_loss, turnover_pct=turn_pct)
    trade_ctx = build_trade_context(trade_impact) if trade_impact else None

    detected_tensions: List[Dict[str, str]] = []
    capm_rets = port_ctx.get("capm_expected_returns_pct", {})
    eq_vals = port_ctx.get("equity_valuations", {})
    for tk, v in eq_vals.items():
        if v.get("dcf_supported") and v.get("dcf_upside_downside_pct") is not None:
            upside = v["dcf_upside_downside_pct"]
            exp_r = capm_rets.get(tk)
            if exp_r is not None and exp_r >= 9.0 and upside < -15.0:
                detected_tensions.append({
                    "type": "HIGH_CAPM_VS_NEGATIVE_DCF_GAP",
                    "ticker": tk,
                    "detail": (
                        f"{tk} has high CAPM modeled return ({exp_r:.2f}%) yet trades above FCFF intrinsic value "
                        f"(${v['fcff_base_per_share']:.2f} vs ${v['market_price']:.2f}, gap {upside:.2f}%)."
                    ),
                })

    mandate = port_ctx["mandate"]
    if not mandate.get("mandatory_compliant", True):
        detected_tensions.append({
            "type": "MANDATORY_MANDATE_FAILURE",
            "ticker": "PORTFOLIO",
            "detail": f"Active portfolio is NON-COMPLIANT: {'; '.join(mandate.get('mandatory_failures', []))}.",
        })
    if not port_ctx["portfolio_summary"]["pooled_fund_lookthrough_available"]:
        detected_tensions.append({
            "type": "UNAVAILABLE_ETF_LOOKTHROUGH",
            "ticker": "ETFS",
            "detail": "Direct issuer checks omit underlying ETF constituents (SPY/QQQ/ACWI/LQD); true concentration cannot be certified.",
        })
    if trade_ctx:
        d = trade_ctx["deltas"]
        if d.get("net_expected_return_pp", 0.0) > 0 and (d.get("forward_sharpe_delta", 0.0) < 0 or not trade_ctx["post_mandate"].get("mandatory_compliant", True)):
            detected_tensions.append({
                "type": "RETURN_UP_SHARPE_OR_MANDATE_DOWN",
                "ticker": trade_ctx["trade_summary"]["ticker"],
                "detail": (
                    f"Simulated trade increases modeled net return by {d['net_expected_return_pp']:+.2f} pp, "
                    f"but volatility shifts {d['volatility_pp']:+.2f} pp, Sharpe changes {d['forward_sharpe_delta']:+.3f}, "
                    f"and post-trade mandate is {trade_ctx['post_mandate']['overall_verdict']}."
                ),
            })
    if stress_result and not stress_result.get("corporate_validation_passed", True):
        detected_tensions.append({
            "type": "CORPORATE_FAILURE_PROPAGATED_TO_UNAVAILABLE_STRESS",
            "ticker": str(stress_result.get("target_ticker", "")),
            "detail": f"Stress scenario failed corporate validation ({stress_result.get('corporate_error')}); downstream loss is UNAVAILABLE.",
        })

    hist = port_ctx["historical_trailing"]
    fwd = port_ctx["modeled_forward"]
    if hist.get("historical_ann_arith_return_pct", 0.0) > fwd.get("net_expected_return_pct", 0.0):
        detected_tensions.append({
            "type": "HISTORICAL_OUTPERFORMANCE_VS_FORWARD_MODEL",
            "ticker": "PORTFOLIO",
            "detail": (
                f"Trailing 60m return ({hist['historical_ann_arith_return_pct']:.2f}%) exceeds modeled forward net return "
                f"({fwd['net_expected_return_pct']:.2f}%); trailing history cannot be projected as forward yield."
            ),
        })

    ctx: Dict[str, Any] = {
        "context_type": "critical_review",
        "as_of_cutoff": portfolio.as_of_date,
        "portfolio_signature": port_ctx["portfolio_signature"],
        "detected_tensions": detected_tensions,
        "portfolio": {k: v for k, v in port_ctx.items() if k != "numeric_allowlist"},
        "trade_impact": {k: v for k, v in trade_ctx.items() if k != "numeric_allowlist"} if trade_ctx else None,
        "stress_result": stress_result,
        "mandate": mandate,
    }
    ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist(ctx)))
    return ctx
