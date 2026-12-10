"""
ai/trade_analyst.py — AI Trade Impact & Risk-Adjusted Tradeoff Analyst

Evaluates simulated pre/post-trade engine outputs and validates that return-raising
trades that worsen Sharpe or violate mandatory limits are never framed as improvements.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn
from ai.context_builder import build_trade_context, compute_portfolio_signature
from ai.output_validator import validate_ai_response
from ai.portfolio_analyst import run_with_bounded_correction
from ai.prompts import trade_analysis_prompts
from core.models import Portfolio
from core.trade_simulator import TradeImpact


def generate_trade_analysis(
    impact: TradeImpact,
    active_portfolio: Optional[Portfolio] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Generate and validate an AI interpretation of a simulated trade."""
    ctx = build_trade_context(impact)
    sys_p, usr_p = trade_analysis_prompts(ctx)

    env, val, audit = run_with_bounded_correction(
        "trade_analysis",
        sys_p,
        usr_p,
        ctx,
        model,
        manual_raw_response,
        transport_fn,
    )
    if active_portfolio is not None:
        active_sig = compute_portfolio_signature(active_portfolio)
        if active_sig != ctx["portfolio_signature"]:
            val = validate_ai_response(
                "trade_analysis",
                env,
                ctx,
                active_portfolio_signature=active_sig,
            )
    return {
        "task_type": "trade_analysis",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
    }
