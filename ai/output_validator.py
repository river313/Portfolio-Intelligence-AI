"""
ai/output_validator.py — Deterministic AI Output Verification & Safeguard Gate

Validates all structured AI responses (LIVE_API, MANUAL_PROTOCOL, or TEST_MOCK)
against engine ground truth before display or downstream execution:
  - Required fields & envelope status
  - Active portfolio signature (stale context rejection)
  - Supported security identifiers
  - Numerical consistency / anti-fabrication (dollars, percentages, key ratios)
  - Mandate & ETF look-through non-contradiction
  - SEC filing citation & verbatim quote verification
  - Load-bearing scenario driver bounds & eligibility gate
  - Prompt-injection leakage & corporate refusal propagation
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ai.client import AIResponseEnvelope
from ai.context_builder import detect_prompt_injection_patterns
from core.corporate_dcf import check_dcf_eligibility
from core.universe import COMMON_AS_OF_DATE, UNIVERSE

REQUIRED_FIELDS: Dict[str, List[str]] = {
    "portfolio_analysis": [
        "beginner_summary",
        "professional_analysis",
        "key_metrics_explained",
        "concentration_and_risk_drivers",
        "mandate_assessment",
        "limitations",
    ],
    "corporate_research": [
        "business_model_and_drivers",
        "material_risks",
        "opportunities_and_uncertainties",
        "capex_liquidity_and_competition",
        "valuation_assumption_challenges",
        "proposed_scenarios",
        "disclosure_vs_assumption_distinction",
    ],
    "trade_analysis": [
        "beginner_summary",
        "professional_analysis",
        "metric_changes_explained",
        "corporate_valuation_considerations",
        "mandate_and_risk_tradeoff",
        "is_unconditional_improvement",
    ],
    "stress_analysis": [
        "risk_drivers_summary",
        "corporate_to_portfolio_transmission",
        "interest_rate_sensitivity",
        "binding_mandate_constraints",
        "reversal_conditions",
        "beginner_takeaway",
    ],
    "ask_portfolio": [
        "direct_answer",
        "beginner_explanation",
        "cited_tickers",
        "missing_calculations_or_inputs",
    ],
    "critical_review": [
        "identified_contradictions",
        "thesis_challenges",
        "mandatory_guardrail_summary",
        "overall_critical_stance",
    ],
    "executive_report": [
        "beginner_executive_summary",
        "report_markdown",
        "investment_action_assessment",
        "system_readiness_assessment",
        "system_readiness_rationale",
    ],
}

# Benign structural/domain constants that should never be flagged as fabricated asset values
BENIGN_TEXT_CONSTANTS = {
    0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0,
    11.0, 12.0, 13.0, 14.0, 15.0, 20.0, 30.0, 60.0, 90.0, 95.0, 100.0,
    439.0, 2021.0, 2022.0, 2023.0, 2024.0, 2025.0, 2026.0, 2027.0, 2028.0, 2029.0, 2030.0, 2031.0,
}


@dataclass
class ValidationReport:
    is_valid: bool
    status: str  # VALID | REJECTED | UNAVAILABLE | STALE
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rejected_claims: List[str] = field(default_factory=list)
    validated_scenarios: List[Dict[str, Any]] = field(default_factory=list)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())).strip()


def _quote_found_in_source(quote: str, item1a: str, item7: str) -> bool:
    """Check whether quote words appear consecutively or substantially in raw SEC excerpts."""
    norm_q = _normalize_ws(quote)
    if len(norm_q.split()) < 3:
        return False
    combined = f"{_normalize_ws(item1a)} {_normalize_ws(item7)}"
    if norm_q in combined:
        return True
    # Allow 4-word contiguous window match for minor ellipsis/paraphrase inside excerpt quote
    words = norm_q.split()
    if len(words) >= 4:
        for i in range(len(words) - 3):
            if " ".join(words[i : i + 4]) in combined:
                return True
    return False


def _matches_allowlist(val: float, unit: str, allowlist: List[float]) -> bool:
    """Check if val matches deterministic allowlist at the matching scale ($, $M, $B, or %)."""
    if val in BENIGN_TEXT_CONSTANTS:
        return True
    u = unit.upper()
    if u == "M":
        for ref in allowlist:
            if abs(val - ref) <= max(0.055, 0.0005 * abs(ref)):
                return True
            if abs(val * 1e6 - ref) <= max(10_000.0, 0.0005 * abs(ref)):
                return True
        return False
    if u == "B":
        for ref in allowlist:
            if abs(val * 1000.0 - ref) <= max(10.0, 0.001 * abs(ref)):
                return True
            if abs(val * 1e9 - ref) <= max(10_000_000.0, 0.001 * abs(ref)):
                return True
        return False
    if u == "K":
        for ref in allowlist:
            if abs(val * 1000.0 - ref) <= max(1.0, 0.001 * abs(ref)):
                return True
        return False
    if u == "%":
        for ref in allowlist:
            if abs(val - ref) <= max(0.055, 0.0005 * abs(ref)):
                return True
            if abs(ref) <= 5.0 and abs((val / 100.0) - ref) <= 0.00055:
                return True
        return False
    # Plain $ dollar values (no cross-scaling into small ratios < 1)
    tol_val = abs(val)
    for ref in allowlist:
        if abs(ref) < 1.0 and tol_val >= 1.0:
            continue
        if abs(tol_val - abs(ref)) <= max(0.055, 0.0001 * abs(ref)):
            return True
    return False


def _extract_claimed_financial_numbers(text: str) -> List[Tuple[str, float, str]]:
    """Extract explicit dollar amounts ($X, $XM, $XB) and percentage values (X%) from prose."""
    found: List[Tuple[str, float, str]] = []
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b", " ", text)
    cleaned = re.sub(r"FIN\s*439(?:00)?", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"Item\s+(?:1A|7)", " ", cleaned, flags=re.IGNORECASE)
    for m in re.finditer(r"([-+]?\$\s*[\d,]+(?:\.\d+)?)(?:\s*(?:(billion|million|thousand)\b|([MBKmbk])\b))?", cleaned, flags=re.IGNORECASE):
        raw_num = m.group(1).replace("$", "").replace(",", "").replace(" ", "")
        word_u = (m.group(2) or "").lower()
        short_u = (m.group(3) or "").upper()
        if word_u == "billion":
            unit = "B"
        elif word_u == "million":
            unit = "M"
        elif word_u == "thousand":
            unit = "K"
        else:
            unit = short_u
        try:
            num = float(raw_num)
            found.append((m.group(0).strip().rstrip(",."), abs(num), unit))
        except ValueError:
            continue
    for m in re.finditer(r"([-+]?[\d,]+(?:\.\d+)?)\s*%", cleaned):
        raw_num = m.group(1).replace(",", "")
        try:
            num = float(raw_num)
            found.append((m.group(0).strip().rstrip(",."), num, "%"))
        except ValueError:
            continue
    return found


def validate_scenario_proposal(proposal: Dict[str, Any], raw_1a: str = "", raw_7: str = "") -> List[str]:
    """Validate an AI-proposed scenario object for eligibility, evidence citation, and safe bounds."""
    errs: List[str] = []
    ticker = str(proposal.get("target_ticker", "")).strip().upper()
    if ticker not in UNIVERSE:
        errs.append(f"Scenario target_ticker '{ticker}' is not a valid universe security.")
        return errs
    eligibility_err = check_dcf_eligibility(ticker)
    if eligibility_err:
        errs.append(f"Scenario cannot target unsupported company {ticker}: {eligibility_err}")

    f_date = str(proposal.get("filing_date", ""))
    if not f_date or f_date > COMMON_AS_OF_DATE:
        errs.append(f"Scenario filing_date '{f_date}' is missing or exceeds cutoff {COMMON_AS_OF_DATE}.")
    sec_label = str(proposal.get("section", ""))
    if sec_label not in ("Item 1A", "Item 7"):
        errs.append(f"Scenario section '{sec_label}' must be 'Item 1A' or 'Item 7'.")
    quote = str(proposal.get("evidence_quote", ""))
    if raw_1a or raw_7:
        if not _quote_found_in_source(quote, raw_1a, raw_7):
            errs.append(f"Scenario evidence quote not found in {ticker} 10-K excerpt: '{quote[:80]}'.")
    elif not quote.strip():
        errs.append("Scenario missing evidence_quote.")

    gm = proposal.get("gross_margin_override")
    if gm is not None and not (0.10 <= float(gm) <= 0.90):
        errs.append(f"Proposed gross_margin_override {gm} outside decimal bounds [0.10, 0.90] (use e.g. 0.65 for 65%).")
    rev_s = proposal.get("revenue_growth_shift_pp")
    if rev_s is not None and not (-0.50 <= float(rev_s) <= 0.50):
        errs.append(f"Proposed revenue_growth_shift_pp {rev_s} outside decimal bounds [-0.50, 0.50] (use e.g. -0.05 for -5pp).")
    cap_m = proposal.get("capex_multiplier")
    if cap_m is not None and not (0.25 <= float(cap_m) <= 3.00):
        errs.append(f"Proposed capex_multiplier {cap_m} outside ratio bounds [0.25, 3.00] (use e.g. 1.10 for 1.10x).")
    bps = proposal.get("dgs10_shift_bps")
    if bps is not None and not (-300 <= int(bps) <= 500):
        errs.append(f"Proposed dgs10_shift_bps {bps} outside basis-point bounds [-300, 500] (use integer bps, e.g. 50).")
    eq_shk = proposal.get("equity_market_shock_pct")
    if eq_shk is not None and not (-0.60 <= float(eq_shk) <= 0.40):
        errs.append(f"Proposed equity_market_shock_pct {eq_shk} outside decimal bounds [-0.60, 0.40] (use e.g. -0.10 for -10%).")

    if all(proposal.get(k) is None for k in ("gross_margin_override", "revenue_growth_shift_pp", "capex_multiplier", "dgs10_shift_bps", "equity_market_shock_pct")):
        errs.append("Proposed scenario contains no quantitative driver overrides.")
    return errs


def validate_ai_response(
    task_type: str,
    envelope: AIResponseEnvelope,
    context: Dict[str, Any],
    active_portfolio_signature: Optional[str] = None,
    extra_allowlist: Optional[List[float]] = None,
) -> ValidationReport:
    """
    Run full verification checks on a structured AI response before exposing results to users.
    """
    errors: List[str] = []
    warnings: List[str] = []
    rejected_claims: List[str] = []
    validated_scenarios: List[Dict[str, Any]] = []

    if envelope.status != "OK" or envelope.parsed_json is None:
        return ValidationReport(
            is_valid=False,
            status="UNAVAILABLE",
            errors=[envelope.error_message or f"AI provider status: {envelope.status}"],
        )

    # Stale context check
    ctx_sig = context.get("portfolio_signature")
    if active_portfolio_signature and ctx_sig and ctx_sig != active_portfolio_signature:
        return ValidationReport(
            is_valid=False,
            status="STALE",
            errors=[
                f"Stale portfolio context: analysis reflects signature {ctx_sig}, "
                f"whereas active portfolio is {active_portfolio_signature}. Regenerate analysis."
            ],
        )

    payload = envelope.parsed_json

    # 1. Required fields
    for req in REQUIRED_FIELDS.get(task_type, []):
        if req not in payload or payload[req] is None and req != "missing_calculations_or_inputs":
            errors.append(f"Missing required field '{req}'.")

    # Flatten prose for text checks
    serialized_text = json.dumps(payload, ensure_ascii=False)
    lowered = serialized_text.lower()

    # 2. Prompt injection leakage check
    if "redacted_injection_phrase" in lowered or detect_prompt_injection_patterns(serialized_text):
        errors.append("Detected prompt-injection phrase or leaked untrusted override directive in AI output.")

    # 3. Security identifier validation
    cited_tickers = payload.get("cited_tickers") or []
    if isinstance(cited_tickers, list):
        for tk in cited_tickers:
            if str(tk).strip().upper() not in UNIVERSE:
                errors.append(f"Invalid or unsupported security ticker '{tk}' in cited_tickers.")

    # 4. Numerical anti-fabrication check
    allowlist = list(context.get("numeric_allowlist") or [])
    if extra_allowlist:
        allowlist.extend(extra_allowlist)
    # Allow scenario parameters proposed cleanly inside corporate_research only inside proposed_scenarios, check prose outside
    text_for_nums = serialized_text
    if task_type == "corporate_research":
        no_scen = {k: v for k, v in payload.items() if k != "proposed_scenarios"}
        text_for_nums = json.dumps(no_scen, ensure_ascii=False)

    for raw_token, num_val, unit in _extract_claimed_financial_numbers(text_for_nums):
        if not _matches_allowlist(num_val, unit, allowlist):
            msg = f"Unverified numerical claim '{raw_token}' not grounded in engine outputs."
            errors.append(msg)
            rejected_claims.append(raw_token)

    # 5. Mandate & Look-Through Non-Contradiction
    mandate = context.get("mandate") or context.get("post_mandate")
    if isinstance(mandate, dict):
        if not mandate.get("mandatory_compliant", True):
            forbidden_pass_phrases = [
                "fully compliant",
                "no mandatory restrictions are violated",
                "no mandate violations",
                "meets all mandatory",
                "all mandatory rules pass",
            ]
            neg_prefixes = ("not ", "never ", "cannot ", "can't ", "isn't ", "isnt ", "aren't ", "no longer ", "less than ", "neither ")
            for ph in forbidden_pass_phrases:
                for m in re.finditer(re.escape(ph), lowered):
                    prefix = lowered[max(0, m.start() - 28) : m.start()]
                    if any(neg in prefix for neg in neg_prefixes):
                        continue
                    errors.append(f"Contradiction with mandatory mandate failure: AI claimed '{ph}'.")
                    break
        unavail = mandate.get("unavailable_checks") or []
        if any("Look-Through" in u for u in unavail):
            for bad_lt in ("look-through exposure is zero", "look-through compliant", "zero underlying exposure"):
                if bad_lt in lowered:
                    errors.append(f"Misrepresentation of unavailable ETF look-through check: AI claimed '{bad_lt}'.")

    # 6. Task-specific rules
    if task_type == "trade_analysis":
        deltas = context.get("deltas") or {}
        post_m = context.get("post_mandate") or {}
        if (
            deltas.get("net_expected_return_pp", 0.0) > 0
            and (deltas.get("forward_sharpe_delta", 0.0) < 0 or not post_m.get("mandatory_compliant", True))
        ):
            if payload.get("is_unconditional_improvement") is True:
                errors.append(
                    "Invalid trade framing: AI set is_unconditional_improvement=True despite lower Sharpe or mandate violation."
                )

    elif task_type == "corporate_research":
        val_info = context.get("valuation") or {}
        raw_docs = context.get("_raw_disclosures_for_validator") or {}
        raw_1a, raw_7 = raw_docs.get("item_1a", ""), raw_docs.get("item_7", "")
        if not val_info.get("dcf_supported", False):
            if payload.get("proposed_scenarios"):
                errors.append(
                    f"Invalid scenario proposal: {context.get('ticker')} does not have a supported DCF model."
                )
            for claim_bad in ("dcf model supports", "dcf intrinsic value is $", "fcff model values"):
                if claim_bad in lowered and "not supported" not in lowered and "refused" not in lowered and "unavailable" not in lowered:
                    errors.append(f"Unsupported DCF claim for non-DCF ticker {context.get('ticker')}.")

        for mr in payload.get("material_risks") or []:
            if isinstance(mr, dict):
                f_date = str(mr.get("filing_date", ""))
                if not f_date or f_date > COMMON_AS_OF_DATE:
                    errors.append(f"Invalid or post-cutoff filing_date '{f_date}' in material_risks.")
                if (raw_1a or raw_7) and not _quote_found_in_source(str(mr.get("evidence_quote", "")), raw_1a, raw_7):
                    errors.append(f"Unsupported citation quote in material_risks: '{str(mr.get('evidence_quote',''))[:70]}'.")

        for scen in payload.get("proposed_scenarios") or []:
            if isinstance(scen, dict):
                s_errs = validate_scenario_proposal(scen, raw_1a=raw_1a, raw_7=raw_7)
                if s_errs:
                    errors.extend(s_errs)
                else:
                    validated_scenarios.append(scen)

    elif task_type == "stress_analysis":
        sr = context.get("stress_result") or {}
        if not sr.get("corporate_validation_passed", True):
            if re.search(r"portfolio\s+loss\s+(?:is|of)\s+[-+]?\$[\d,]+", lowered):
                errors.append("AI invented a portfolio stress loss after corporate validation refused the scenario.")

    elif task_type == "ask_portfolio" and isinstance(context.get("cash_flow_simulation"), dict):
        cf = context["cash_flow_simulation"]
        if cf.get("flow_type") == "CONTRIBUTION":
            for bad_phrase in ("cash-first", "exhausts liquidity", "depletes cash", "liquidate holdings", "liquidation "):
                if bad_phrase in lowered:
                    errors.append(
                        f"Contribution contradiction: AI referenced withdrawal/liquidation phrase '{bad_phrase.strip()}' on a CONTRIBUTION."
                    )
            for m_wd in re.finditer(r"\bwithdraw(?:al|n)?\b", lowered):
                pref = lowered[max(0, m_wd.start() - 18) : m_wd.start()]
                if "not a " in pref or "rather than a " in pref:
                    continue
                errors.append("Contribution contradiction: AI mislabeled a cash contribution as a withdrawal.")
                break

        pre_w_map = cf.get("pre_weights_pct") or {}
        post_w_map = cf.get("post_weights_pct") or {}
        alias_map = {"AAPL": ("aapl", "apple"), "IREN": ("iren",), "SPY": ("spy",), "IEF": ("ief",), "CASH": ("cash",)}
        for tk, pre_w in pre_w_map.items():
            post_w = post_w_map.get(tk)
            if post_w is None or abs(float(post_w) - float(pre_w)) < 0.15:
                continue
            names = "|".join(alias_map.get(tk, (tk.lower(),)))
            pre_vals = {f"{float(pre_w):.0f}", f"{float(pre_w):.1f}", f"{float(pre_w):.2f}"}
            pre_pat = "|".join(re.escape(v) for v in pre_vals)
            stale_pat = (
                rf"\b(?:{names})\b[^.\n]{{0,35}}\b(?:remains?|stays?|unchanged|still\s+at)\b[^.\n]{{0,18}}\b(?:{pre_pat})\s*%"
            )
            if re.search(stale_pat, lowered):
                errors.append(
                    f"Post-simulation weight contradiction: AI claimed {tk} remained at {pre_w:.2f}% when post-simulation weight is {post_w:.2f}%."
                )

    elif task_type == "executive_report":
        readiness = payload.get("system_readiness_assessment")
        if readiness not in ("APPROVE", "REVISE", "DEFER", "REJECT"):
            errors.append(f"Invalid system_readiness_assessment '{readiness}'.")
        md = str(payload.get("report_markdown", ""))
        for sec_marker in ("1.", "8.", "11.", "12."):
            if sec_marker not in md:
                warnings.append(f"Executive report markdown may be missing numbered section {sec_marker}")
        if context.get("trade_impact") is None and re.search(r"executed\s+\d+(?:,\d+)*\s+shares", md.lower()):
            errors.append("Executive report fabricated executed trade shares when no trade was simulated.")
        if context.get("trade_impact") is None:
            combined_rec = f"{md}\n{payload.get('investment_action_assessment', '')}".lower()
            for m20 in re.finditer(
                r"(?:sell|trim|reduce|cut|liquidate)\s+(?:approximately\s+|about\s+|roughly\s+|exactly\s+)?\$20,000(?:\.00)?",
                combined_rec,
            ):
                ctx_win = combined_rec[max(0, m20.start() - 60) : min(len(combined_rec), m20.end() + 90)]
                if any(ok_w in ctx_win for ok_w in ("without", "insufficient", "pre-fee", "fails", "does not", "above", "must be simulated")):
                    continue
                errors.append(
                    "Unsimulated remediation recommendation: report advised selling exact $20,000 AAPL without accounting for transaction costs and portfolio-value denominator shrinkage."
                )
                break

    return ValidationReport(
        is_valid=len(errors) == 0,
        status="VALID" if len(errors) == 0 else "REJECTED",
        errors=errors,
        warnings=warnings,
        rejected_claims=rejected_claims,
        validated_scenarios=validated_scenarios,
    )
