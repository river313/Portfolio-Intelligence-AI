"""
ai/trade_analyst.py — AI Trade Impact & Risk-Adjusted Tradeoff Analyst

Evaluates simulated pre/post-trade engine outputs and validates that return-raising
trades that worsen Sharpe or violate mandatory limits are never framed as improvements.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn, call_genai_chat, ingest_manual_protocol_response
from ai.context_builder import build_trade_context, compute_portfolio_signature
from ai.output_validator import validate_ai_response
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

    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, transport_fn=transport_fn)

    val = validate_ai_response(
        "trade_analysis",
        env,
        ctx,
        active_portfolio_signature=compute_portfolio_signature(active_portfolio) if active_portfolio else None,
    )
    return {
        "task_type": "trade_analysis",
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
    }
