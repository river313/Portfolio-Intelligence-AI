"""
ai/risk_analyst.py — AI Risk Attribution & Stress-Test Transmission Analyst

Interprets covariance risk contributions, bond duration exposure, corporate-to-portfolio
valuation convergence, binding constraints, and reversal conditions while respecting
corporate model refusals without fabricating stress losses.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn, call_genai_chat, ingest_manual_protocol_response
from ai.context_builder import (
    build_critical_review_context,
    build_stress_context,
    compute_portfolio_signature,
)
from ai.output_validator import validate_ai_response
from ai.prompts import critical_review_prompts, risk_analysis_prompts
from core.models import Portfolio, ScenarioDefinition
from core.trade_simulator import TradeImpact


def generate_stress_analysis(
    portfolio: Portfolio,
    scenario: ScenarioDefinition,
    stress_result: Dict[str, Any],
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Generate and validate AI risk-transmission analysis from stress-test outputs."""
    ctx = build_stress_context(portfolio, scenario, stress_result)
    sys_p, usr_p = risk_analysis_prompts(ctx)

    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, transport_fn=transport_fn)

    val = validate_ai_response(
        "stress_analysis",
        env,
        ctx,
        active_portfolio_signature=compute_portfolio_signature(portfolio),
    )
    return {
        "task_type": "stress_analysis",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
    }


def generate_critical_review(
    portfolio: Portfolio,
    trade_impact: Optional[TradeImpact] = None,
    stress_result: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Feature 5: Challenge investment theses and synthesize cross-component contradictions."""
    ctx = build_critical_review_context(portfolio, trade_impact=trade_impact, stress_result=stress_result)
    sys_p, usr_p = critical_review_prompts(ctx)

    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, transport_fn=transport_fn)

    val = validate_ai_response(
        "critical_review",
        env,
        ctx,
        active_portfolio_signature=ctx["portfolio_signature"],
    )
    return {
        "task_type": "critical_review",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
    }
