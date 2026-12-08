"""
ai/corporate_analyst.py — AI Corporate Research Analyst & Load-Bearing Scenario Bridge

Implements the 9-step load-bearing AI workflow:
  1. Retrieve verified pre-cutoff 10-K excerpts (`data/snapshots/disclosures/`)
  2. Interpret unstructured risk factors & MD&A via GenAI
  3. Identify risks/catalysts linked to DCF operating/discount drivers
  4. Generate structured, citation-backed scenario proposals
  5. Validate quotes, filing dates, DCF eligibility, and numeric bounds
  6. Require explicit human confirmation before executing proposed assumptions
  7-9. Run deterministic DCF + portfolio stress bridge and feed validated results onward
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ai.client import TransportFn, call_genai_chat, get_rate_limit_status, ingest_manual_protocol_response
from ai.context_builder import build_corporate_context, compute_portfolio_signature
from ai.output_validator import validate_ai_response, validate_scenario_proposal
from ai.prompts import corporate_research_prompts
from core.models import Portfolio, ScenarioDefinition
from core.scenario_bridge import run_corporate_to_portfolio_stress
from core.universe import COMMON_AS_OF_DATE


def generate_corporate_research(
    ticker: str,
    portfolio: Optional[Portfolio] = None,
    model: Optional[str] = None,
    manual_raw_response: Optional[str] = None,
    transport_fn: Optional[TransportFn] = None,
) -> Dict[str, Any]:
    """Interpret company 10-K disclosures and propose validated scenario candidates."""
    ctx = build_corporate_context(ticker, portfolio=portfolio)
    sys_p, usr_p = corporate_research_prompts(ctx)

    if manual_raw_response is not None:
        env = ingest_manual_protocol_response(manual_raw_response)
    else:
        env = call_genai_chat(sys_p, usr_p, model=model, transport_fn=transport_fn)

    val = validate_ai_response(
        "corporate_research",
        env,
        ctx,
        active_portfolio_signature=compute_portfolio_signature(portfolio) if portfolio else None,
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
            f"Ensure EVERY scenario inside 'proposed_scenarios' specifies at least one non-null quantitative override "
            f"(remove any scenario that has all null overrides), copy evidence quotes verbatim character-for-character "
            f"from the excerpt text, and only cite numbers present in the supplied JSON."
        )
        retry_env = call_genai_chat(sys_p, fix_usr, model=model, transport_fn=transport_fn)
        retry_val = validate_ai_response(
            "corporate_research",
            retry_env,
            ctx,
            active_portfolio_signature=compute_portfolio_signature(portfolio) if portfolio else None,
        )
        env = retry_env
        val = retry_val
        retry_recovered = val.is_valid

    return {
        "task_type": "corporate_research",
        "ticker": ctx["ticker"],
        "portfolio_signature": ctx["portfolio_signature"],
        "envelope": env,
        "validation": val,
        "context": ctx,
        "manual_prompt_bundle": env.manual_prompt_bundle,
        "corrective_audit": {
            "attempted": retry_attempted,
            "recovered": retry_recovered,
            "initial_errors": initial_errors,
            "final_status": val.status,
        },
    }


def execute_confirmed_scenario_proposal(
    portfolio: Portfolio,
    proposal: Dict[str, Any],
    human_confirmed: bool,
    raw_item_1a: str = "",
    raw_item_7: str = "",
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Dict[str, Any]:
    """
    Load-bearing Step 6-8 gate:
    AI proposes qualitative -> quantitative scenario drivers, validation checks evidence/bounds,
    and human confirmation is strictly required before running deterministic DCF & portfolio stress.
    """
    if not human_confirmed:
        raise PermissionError(
            "Human confirmation is required before passing AI-proposed scenario assumptions into deterministic financial engines."
        )

    errs = validate_scenario_proposal(proposal, raw_1a=raw_item_1a, raw_7=raw_item_7)
    if errs:
        raise ValueError("AI scenario proposal failed validation: " + "; ".join(errs))

    scen = ScenarioDefinition(
        scenario_id=f"AI-PROP-{str(proposal['target_ticker']).upper()}",
        label=str(proposal.get("label", "AI Disclosure-Backed Scenario")),
        target_ticker=str(proposal["target_ticker"]).upper(),
        gross_margin_override=float(proposal["gross_margin_override"]) if proposal.get("gross_margin_override") is not None else None,
        revenue_growth_shift_pp=float(proposal["revenue_growth_shift_pp"]) if proposal.get("revenue_growth_shift_pp") is not None else 0.0,
        capex_multiplier=float(proposal["capex_multiplier"]) if proposal.get("capex_multiplier") is not None else 1.0,
        dgs10_shift_bps=int(proposal["dgs10_shift_bps"]) if proposal.get("dgs10_shift_bps") is not None else 0,
        equity_market_shock_pct=float(proposal["equity_market_shock_pct"]) if proposal.get("equity_market_shock_pct") is not None else 0.0,
    )
    stress_out = run_corporate_to_portfolio_stress(portfolio, scen, as_of_date=as_of_date)
    return {
        "human_confirmed": True,
        "source_classification": "AI-Proposed / Human-Confirmed Scenario (distinct from SEC historical facts)",
        "proposal_evidence": {
            "filing_date": proposal.get("filing_date"),
            "section": proposal.get("section"),
            "evidence_quote": proposal.get("evidence_quote"),
            "rationale": proposal.get("rationale"),
        },
        "scenario_definition": scen,
        "stress_result": stress_out,
    }
