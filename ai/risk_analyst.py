"""
ai/risk_analyst.py — AI Risk Attribution & Stress-Test Transmission Analyst

Interprets covariance risk contributions, bond duration exposure, corporate-to-portfolio
valuation convergence, binding constraints, and reversal conditions while respecting
corporate model refusals without fabricating stress losses.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn
from ai.context_builder import (
    build_critical_review_context,
    build_stress_context,
)
from ai.portfolio_analyst import run_with_bounded_correction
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

    env, val, audit = run_with_bounded_correction(
        "stress_analysis",
        sys_p,
        usr_p,
        ctx,
        model,
        manual_raw_response,
        transport_fn,
    )
    return {
        "task_type": "stress_analysis",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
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

    env, val, audit = run_with_bounded_correction(
        "critical_review",
        sys_p,
        usr_p,
        ctx,
        model,
        manual_raw_response,
        transport_fn,
    )
    return {
        "task_type": "critical_review",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
    }
