"""
ai/portfolio_analyst.py — AI Portfolio Analyst & Ask Your Portfolio Q&A

Provides two-level grounded explanations (beginner + institutional) tied dynamically
to active portfolio state signatures, plus natural-language Q&A backed by deterministic
engine lookups.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import DEFAULT_TIMEOUT_SEC, AIResponseEnvelope, TransportFn, call_genai_chat, get_rate_limit_status, ingest_manual_protocol_response
from ai.context_builder import build_portfolio_context, compute_portfolio_signature
from ai.output_validator import ValidationReport, validate_ai_response
from ai.prompts import ask_portfolio_prompts, portfolio_analysis_prompts
from core.corporate_dcf import value_company
from core.models import Portfolio
from core.portfolio_engine import analyze_portfolio
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE


def is_analysis_stale(analysis_result: Dict[str, Any], active_portfolio: Portfolio) -> bool:
    """Return True if the active portfolio changed since this AI result was generated."""
    sig = analysis_result.get("portfolio_signature")
    if not sig:
        return True
    return sig != compute_portfolio_signature(active_portfolio)


def run_with_bounded_correction(
    task_type: str,
    sys_p: str,
    usr_p: str,
    ctx: Dict[str, Any],
    model: Optional[str],
    manual_raw_response: Optional[str],
    transport_fn: Optional[TransportFn],
    extra_allowlist: Optional[list] = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> tuple[AIResponseEnvelope, ValidationReport, Dict[str, Any]]:
    """Run generation + strict validation, allowing at most one bounded corrective retry on REJECTED."""
    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, timeout_sec=timeout_sec, transport_fn=transport_fn)

    val = validate_ai_response(
        task_type,
        env,
        ctx,
        active_portfolio_signature=ctx["portfolio_signature"],
        extra_allowlist=extra_allowlist,
    )
    initial_errors = list(val.errors)
    retry_attempted = False
    retry_recovered = False

    if (
        manual_raw_response is None
        and env.status == "OK"
        and val.status == "REJECTED"
        and get_rate_limit_status()["remaining_last_60s"] > 0
    ):
        retry_attempted = True
        fix_usr = (
            f"{usr_p}\n\n"
            f"VALIDATOR REJECTION FEEDBACK (CORRECTIVE RETRY 1/1):\n"
            f"Your previous JSON output was rejected for these exact reasons: {val.errors}.\n"
            f"Do NOT calculate or convert percentages/bps into unprinted dollar amounts "
            f"(for example quote 8.00% limit or 18.48 bps directly rather than converting into $80,000 or $1,848). "
            f"Fix ONLY the rejected claims while preserving the exact JSON schema."
        )
        retry_env = call_genai_chat(sys_p, fix_usr, model=model, timeout_sec=timeout_sec, transport_fn=transport_fn)
        retry_val = validate_ai_response(
            task_type,
            retry_env,
            ctx,
            active_portfolio_signature=ctx["portfolio_signature"],
            extra_allowlist=extra_allowlist,
        )
        env = retry_env
        val = retry_val
        retry_recovered = val.is_valid

    return env, val, {
        "attempted": retry_attempted,
        "recovered": retry_recovered,
        "initial_errors": initial_errors,
        "final_status": val.status,
    }


def generate_portfolio_analysis(
    portfolio: Portfolio,
    scenario_loss_pct: Optional[float] = None,
    turnover_pct: Optional[float] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Generate and validate dual-level portfolio intelligence for the active portfolio."""
    ctx = build_portfolio_context(portfolio, scenario_loss_pct=scenario_loss_pct, turnover_pct=turnover_pct)
    sys_p, usr_p = portfolio_analysis_prompts(ctx)
    env, val, audit = run_with_bounded_correction(
        "portfolio_analysis", sys_p, usr_p, ctx, model, manual_raw_response, transport_fn
    )
    return {
        "task_type": "portfolio_analysis",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
    }


def _collect_question_engine_lookup(portfolio: Portfolio, question: str) -> Dict[str, Any]:
    """Attach relevant deterministic lookups (e.g. DCF valuation if ticker asked) without guessing."""
    q_up = question.upper()
    extra: Dict[str, Any] = {}
    for t in ALL_MARKET_TICKERS:
        if t in q_up or (t == "AAPL" and "APPLE" in q_up) or (t == "JPM" and "JPMORGAN" in q_up):
            val = value_company(t, as_of_date=portfolio.as_of_date)
            extra.setdefault("referenced_valuations", {})[t] = {
                "dcf_supported": val.dcf_supported,
                "market_price": round(val.market_price, 2) if val.market_price else None,
                "fcff_base_per_share": val.fcff_base_per_share,
                "fcff_bear_per_share": val.fcff_bear_per_share,
                "fcff_bull_per_share": val.fcff_bull_per_share,
                "dcf_upside_downside_pct": val.dcf_upside_downside_pct,
                "refusal_reason": val.refusal_reason,
            }
    if "INTEREST RATE" in q_up or "RATES INCREASE" in q_up:
        an = analyze_portfolio(portfolio)
        extra["bond_duration_note"] = {
            "IEF_duration_years": 7.30,
            "LQD_duration_years": 8.20,
            "BIL_duration_years": 0.25,
            "held_bond_positions": [p for p in an["positions"] if p["asset_class"] != "equity"],
        }
    return extra


def answer_portfolio_question(
    portfolio: Portfolio,
    question: str,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Answer natural-language portfolio questions using verified engine state and lookups."""
    ctx = build_portfolio_context(portfolio)
    extra = _collect_question_engine_lookup(portfolio, question)
    from ai.context_builder import _extract_numeric_allowlist
    extra_nums = _extract_numeric_allowlist(extra)
    sys_p, usr_p = ask_portfolio_prompts(ctx, question, extra_engine_result=extra or None)
    env, val, audit = run_with_bounded_correction(
        "ask_portfolio",
        sys_p,
        usr_p,
        ctx,
        model,
        manual_raw_response,
        transport_fn,
        extra_allowlist=extra_nums,
    )

    return {
        "task_type": "ask_portfolio",
        "question": question,
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "extra_engine_lookup": extra,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
    }
