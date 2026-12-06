"""
ai/report_generator.py — Personalized 14-Section Executive Portfolio Report Generator

Combines active portfolio analytics, corporate valuation evidence, optional trade impact,
optional stress-test results, mandate compliance, and dual decision assessments into
a structured report exportable as Markdown. Never fabricates unrun analyses.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn, call_genai_chat, ingest_manual_protocol_response
from ai.context_builder import (
    _extract_numeric_allowlist,
    build_portfolio_context,
    build_trade_context,
)
from ai.output_validator import validate_ai_response
from ai.prompts import executive_report_prompts
from core.models import Portfolio
from core.trade_simulator import TradeImpact


def generate_executive_report(
    portfolio: Portfolio,
    trade_impact: Optional[TradeImpact] = None,
    stress_result: Optional[Dict[str, Any]] = None,
    corporate_research_summary: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Build verified session bundle, generate 14-section AI report, and validate all claims."""
    scen_loss = (
        stress_result.get("portfolio_pct_impact")
        if stress_result and stress_result.get("corporate_validation_passed")
        else None
    )
    turn_pct = trade_impact.turnover_pct if trade_impact else None
    port_ctx = build_portfolio_context(portfolio, scenario_loss_pct=scen_loss, turnover_pct=turn_pct)
    trade_ctx = build_trade_context(trade_impact) if trade_impact else None

    bundle_ctx: Dict[str, Any] = {
        "context_type": "executive_report",
        "as_of_cutoff": portfolio.as_of_date,
        "portfolio_signature": port_ctx["portfolio_signature"],
        "portfolio": {k: v for k, v in port_ctx.items() if k != "numeric_allowlist"},
        "trade_impact": {k: v for k, v in trade_ctx.items() if k != "numeric_allowlist"} if trade_ctx else None,
        "stress_result": stress_result,
        "corporate_research_summary": corporate_research_summary,
        "mandate": port_ctx["mandate"],
    }
    bundle_ctx["numeric_allowlist"] = sorted(set(round(x, 4) for x in _extract_numeric_allowlist(bundle_ctx)))

    sys_p, usr_p = executive_report_prompts(bundle_ctx)
    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, transport_fn=transport_fn)

    val = validate_ai_response(
        "executive_report",
        env,
        bundle_ctx,
        active_portfolio_signature=port_ctx["portfolio_signature"],
    )
    return {
        "task_type": "executive_report",
        "portfolio_signature": port_ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": bundle_ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
    }
