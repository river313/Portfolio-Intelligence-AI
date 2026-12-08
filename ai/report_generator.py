"""
ai/report_generator.py — Personalized 12-Section Executive Portfolio Report Generator

Combines active portfolio analytics, corporate valuation evidence, optional trade impact,
optional stress-test results, mandate compliance, and dual decision assessments into
a structured report exportable as Markdown and PDF. Never fabricates unrun analyses.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn
from ai.context_builder import (
    _extract_numeric_allowlist,
    build_portfolio_context,
    build_trade_context,
)
from ai.portfolio_analyst import run_with_bounded_correction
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
    """Build verified session bundle, generate 12-section AI report, and validate all claims."""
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
    env, val, audit = run_with_bounded_correction(
        "executive_report",
        sys_p,
        usr_p,
        bundle_ctx,
        model,
        manual_raw_response,
        transport_fn,
        timeout_sec=90,
    )

    return {
        "task_type": "executive_report",
        "portfolio_signature": port_ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": bundle_ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": audit,
    }
