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


def explain_cash_flow_impact(
    portfolio: Portfolio,
    impact: Any,
    sensitivity_rows: Optional[list] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Generate a validated AI explanation of a deterministic withdrawal or contribution impact."""
    from ai.context_builder import _extract_numeric_allowlist

    ctx = build_portfolio_context(portfolio)
    pre_fwd = impact.pre_analytics["modeled_forward"]
    post_fwd = impact.post_analytics["modeled_forward"]
    pre_var = impact.pre_analytics["parametric_downside_risk"]
    post_var = impact.post_analytics["parametric_downside_risk"]
    post_weights_pct = {k: round(float(v) * 100.0, 2) for k, v in impact.post_analytics.get("weights", {}).items()}
    post_positions_detail = []
    max_cap_pct = float(portfolio.constraints.max_single_issuer_pct)
    post_tot = float(impact.post_analytics["total_value"])
    for pos in impact.post_analytics.get("positions", []):
        w_pct = float(pos["weight_pct"])
        mv = float(pos["market_value"])
        excess_usd = max(0.0, mv - (max_cap_pct / 100.0) * post_tot) if not pos.get("exempt_from_issuer_limit") else 0.0
        post_positions_detail.append(
            {
                "ticker": pos["ticker"],
                "market_value_usd": round(mv, 2),
                "post_weight_pct": round(w_pct, 2),
                "excess_above_issuer_cap_usd": round(excess_usd, 2),
            }
        )

    extra = {
        "cash_flow_simulation": {
            "flow_type": impact.flow_type,
            "funding_method": impact.funding_method,
            "requested_amount_usd": impact.requested_amount_usd,
            "net_external_cash_flow_usd": impact.net_external_cash_flow_usd,
            "cash_change_usd": impact.cash_change_usd,
            "gross_securities_traded_usd": impact.gross_securities_traded_usd,
            "transaction_cost_usd": impact.transaction_cost_usd,
            "turnover_pct": impact.turnover_pct,
            "weights_invariant": impact.weights_invariant,
            "pre_weights_pct": {k: round(float(v) * 100.0, 2) for k, v in impact.pre_analytics.get("weights", {}).items()},
            "post_weights_pct": post_weights_pct,
            "post_holdings_detail": post_positions_detail,
            "pre_metrics": {
                "total_value": impact.pre_analytics["total_value"],
                "cash_balance": impact.pre_analytics["cash_balance"],
                "cash_weight_pct": impact.pre_analytics["cash_weight_pct"],
                "net_expected_return_pct": pre_fwd["net_expected_return_pct"],
                "expected_annual_dollar_gain": pre_fwd["expected_annual_dollar_gain"],
                "annualized_volatility_pct": pre_fwd["annualized_volatility_pct"],
                "forward_sharpe_ratio": pre_fwd["forward_sharpe_ratio"],
                "one_year_95_var_pct": pre_var["one_year_95_var_pct"],
                "one_year_95_var_usd": pre_var.get("one_year_95_var_usd"),
            },
            "post_metrics": {
                "total_value": impact.post_analytics["total_value"],
                "cash_balance": impact.post_analytics["cash_balance"],
                "cash_weight_pct": impact.post_analytics["cash_weight_pct"],
                "net_expected_return_pct": post_fwd["net_expected_return_pct"],
                "expected_annual_dollar_gain": post_fwd["expected_annual_dollar_gain"],
                "annualized_volatility_pct": post_fwd["annualized_volatility_pct"],
                "forward_sharpe_ratio": post_fwd["forward_sharpe_ratio"],
                "one_year_95_var_pct": post_var["one_year_95_var_pct"],
                "one_year_95_var_usd": post_var.get("one_year_95_var_usd"),
            },
            "deltas": impact.deltas,
            "per_ticker_actions": impact.per_ticker_actions,
            "pre_mandate_compliant": impact.pre_mandate.get("mandatory_compliant"),
            "post_mandate_compliant": impact.post_mandate.get("mandatory_compliant"),
            "post_mandate_verdict": impact.post_mandate.get("overall_verdict"),
            "post_mandate_breaches": impact.post_mandate.get("mandatory_failures", []),
            "post_mandate_rules": [
                {
                    "rule": r.get("name"),
                    "actual": r.get("actual"),
                    "limit": r.get("limit"),
                    "status": r.get("status"),
                }
                for r in impact.post_mandate.get("rules", [])
                if r.get("status") in ("FAIL", "UNAVAILABLE")
            ],
            "withdrawal_sensitivity_table": sensitivity_rows or [],
        }
    }
    ctx_for_validator = dict(ctx)
    ctx_for_validator["cash_flow_simulation"] = extra["cash_flow_simulation"]
    extra_nums = _extract_numeric_allowlist(extra)
    question = (
        f"Explain ONLY the post-simulation impact of this deterministic {impact.flow_type} "
        f"(${impact.requested_amount_usd:,.2f}, method: {impact.funding_method}). "
        f"Provide one concise direct_answer (1-2 sentences) and a non-duplicative beginner_explanation explaining WHY return, volatility, cash, and holding weights changed. "
        f"CRITICAL ACCURACY RULES: (1) External cash flows are NOT investment profits or losses; "
        f"(2) Distinguish pre-simulation values vs. post-simulation values explicitly using `post_weights_pct`, `post_holdings_detail`, and `post_mandate_rules` "
        f"(never say a holding weight remained at its baseline value when `post_weights_pct` changed); "
        f"(3) If `flow_type` is CONTRIBUTION, NEVER mention withdrawals, liquidations, or cash-first liquidity exhaustion; "
        f"(4) Expected dollar gains are modeled expectations, not guaranteed income."
    )
    sys_p, usr_p = ask_portfolio_prompts(ctx, question, extra_engine_result=extra)
    env, val, audit = run_with_bounded_correction(
        "ask_portfolio",
        sys_p,
        usr_p,
        ctx_for_validator,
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


def analyze_external_headline(
    portfolio: Portfolio,
    ticker: str,
    headline_or_text: str,
    headline_meta: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """
    Analyze a user-selected headline or external disclosure snippet qualitatively against
    the company's 2026-12-04 PIT valuation and active portfolio risk share.
    Strictly labels output as headline-based and separate from historical PIT data.
    """
    from ai.context_builder import _extract_numeric_allowlist, sanitize_external_disclosure_text

    t_up = ticker.strip().upper()
    ctx = build_portfolio_context(portfolio)
    val_res = value_company(t_up, as_of_date=portfolio.as_of_date)
    an = analyze_portfolio(portfolio)
    held_mv = next((p["market_value"] for p in an["positions"] if p["ticker"] == t_up), 0.0)
    held_w = next((p["weight_pct"] for p in an["positions"] if p["ticker"] == t_up), 0.0)
    risk_share = an["risk_contributions_pct"].get(t_up, 0.0)
    sanitized = sanitize_external_disclosure_text(headline_or_text)

    extra = {
        "external_headline_context": {
            "ticker": t_up,
            "scope_note": f"Headline-based qualitative relevance check; separate from {portfolio.as_of_date} PIT snapshot.",
            "sanitized_headline_or_snippet": sanitized["sanitized_text"],
            "metadata": headline_meta or {},
            "pit_valuation": {
                "dcf_supported": val_res.dcf_supported,
                "market_price": val_res.market_price,
                "fcff_base_per_share": val_res.fcff_base_per_share,
                "dcf_upside_downside_pct": val_res.dcf_upside_downside_pct,
                "fcfe_upside_downside_pct": val_res.fcfe_upside_downside_pct,
                "refusal_reason": val_res.refusal_reason,
            },
            "portfolio_exposure": {
                "held_market_value_usd": round(held_mv, 2),
                "portfolio_weight_pct": round(held_w, 2),
                "variance_risk_contribution_pct": round(float(risk_share), 2),
            },
        }
    }
    extra_nums = _extract_numeric_allowlist(extra)
    question = (
        f"Analyze how this external headline/snippet for {t_up} could matter to revenue drivers, margins, CapEx, "
        f"valuation assumptions, and portfolio risk. State clearly in missing_calculations_or_inputs that this is "
        f"headline-based qualitative commentary separate from the {portfolio.as_of_date} PIT model and requires "
        f"user confirmation of hypothetical stress parameters in Decision Lab before updating any numbers."
    )
    sys_p, usr_p = ask_portfolio_prompts(ctx, question, extra_engine_result=extra)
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
