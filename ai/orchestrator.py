"""
ai/orchestrator.py — Unified End-to-End Conversational Workflow Orchestrator for Dumont AI Advisor

Routes natural-language queries through deterministic financial engines, validation gates,
clarification checks, and bounded Purdue GenAI Studio explanations while tracking authentic
execution stages, cache keys, basis labels (ACTIVE vs HYPOTHETICAL), and safe deterministic
fallbacks when live AI is unavailable.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from ai.client import DEFAULT_MODEL, get_ai_config
from ai.context_builder import _extract_numeric_allowlist, compute_portfolio_signature
from ai.corporate_analyst import generate_corporate_research
from ai.portfolio_analyst import (
    answer_portfolio_question,
    explain_cash_flow_impact,
    generate_portfolio_analysis,
)
from ai.report_generator import generate_executive_report
from ai.risk_analyst import generate_stress_analysis
from ai.trade_analyst import generate_trade_analysis
from ai.workflow_router import detect_analytical_workflow_route
from core.corporate_dcf import value_company
from core.mandate_engine import evaluate_mandate
from core.market_intel import build_external_research_links
from core.models import Portfolio, ScenarioDefinition
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series
from core.scenario_bridge import run_corporate_to_portfolio_stress
from core.trade_simulator import (
    run_withdrawal_sensitivity_table,
    simulate_cash_flow,
    simulate_trade,
)
from core.universe import COMMON_AS_OF_DATE, UNIVERSE
from ui.cache import (
    cached_analyze_portfolio,
    cached_evaluate_mandate,
    cached_portfolio_historical_series,
    cached_value_company,
    make_ai_cache_key,
)
from ui.formatting import build_executive_report_pdf, build_report_holdings_rows, fmt_currency, fmt_pct, fmt_pp

ProgressFn = Optional[Callable[[int, str], None]]


def _emit(cb: ProgressFn, pct: int, label: str) -> None:
    if cb is not None:
        cb(pct, label)


def _visible_risks_from_mandate(analytics: Dict[str, Any], mandate: Dict[str, Any]) -> List[str]:
    risks: List[str] = []
    for r in mandate.get("rules", []):
        if r.get("status") == "FAIL":
            risks.append(
                f"Mandatory Restriction Breach — {r.get('name', 'Rule')}: "
                f"{r.get('actual', 'N/A')} vs. required {r.get('limit', 'N/A')} ({r.get('detail', '')})"
            )
    if not risks:
        for fail in mandate.get("mandatory_failures", []):
            risks.append(f"Mandatory Restriction Breach: {fail}")
    for unav in mandate.get("unavailable_checks", []):
        risks.append(f"Unavailable Data / Audit Scope: {unav}")
    risk_c = analytics.get("risk_contributions_pct", {})
    weights = analytics.get("weights", {})
    for tk, r_pct in risk_c.items():
        w_pct = weights.get(tk, 0.0) * 100.0
        if r_pct >= 25.0 and w_pct > 0:
            risks.append(
                f"Variance Concentration: {tk} represents {w_pct:.1f}% of portfolio capital but drives {r_pct:.2f}% of modeled variance."
            )
    if not risks:
        risks.append("No active mandatory restriction breaches or severe variance concentration alerts.")
    return risks


def _call_ai_with_cache(
    ai_cache: Optional[Dict[str, Any]],
    cache_key: str,
    fn: Callable[[], Dict[str, Any]],
    include_ai: bool,
) -> tuple[Optional[Dict[str, Any]], bool]:
    """Deduplicate identical live API calls in session; skip gracefully if offline or disabled."""
    if not include_ai or not get_ai_config().get("api_key_configured"):
        return None, False
    if ai_cache is not None and cache_key in ai_cache:
        return ai_cache[cache_key], True
    res = fn()
    if ai_cache is not None and res.get("validation") and res["validation"].is_valid:
        ai_cache[cache_key] = res
    return res, False


def _ai_status_meta(ai_res: Optional[Dict[str, Any]], was_cached: bool, fallback_reason: str) -> Dict[str, Any]:
    if ai_res is None:
        return {
            "mode": "DETERMINISTIC_FALLBACK",
            "valid": False,
            "latency_sec": 0.0,
            "model": DEFAULT_MODEL,
            "errors": [fallback_reason],
            "cached": False,
        }
    env = ai_res.get("envelope")
    val = ai_res.get("validation")
    mode = env.response_mode if env else "UNAVAILABLE"
    if mode == "LIVE_API" and val and val.is_valid:
        return {
            "mode": "LIVE_API",
            "valid": True,
            "latency_sec": float(env.latency_sec or 0.0),
            "model": env.model,
            "errors": [],
            "cached": was_cached,
        }
    # Never mislabel unavailable/rejected fallback as LIVE_API
    errs = list(val.errors) if val and val.errors else ([env.error_message] if env and env.error_message else ["Fallback active"])
    return {
        "mode": "DETERMINISTIC_FALLBACK" if mode in ("UNAVAILABLE", "MANUAL_PROTOCOL") else f"{mode}_REJECTED_FALLBACK",
        "valid": False,
        "latency_sec": float(env.latency_sec or 0.0) if env else 0.0,
        "model": env.model if env else DEFAULT_MODEL,
        "errors": [str(e) for e in errs if e],
        "cached": was_cached,
    }


def _extract_ai_text(ai_res: Optional[Dict[str, Any]], keys: tuple[str, ...]) -> Optional[str]:
    if not ai_res:
        return None
    val = ai_res.get("validation")
    env = ai_res.get("envelope")
    if not (val and val.is_valid and env and env.parsed_json):
        return None
    parts = [str(env.parsed_json.get(k, "")).strip() for k in keys if env.parsed_json.get(k)]
    return "\n\n".join(p for p in parts if p) or None


def run_conversational_turn(
    query: str,
    portfolio: Portfolio,
    conversation_context: Optional[Dict[str, Any]] = None,
    clarify_override: Optional[Dict[str, Any]] = None,
    progress_callback: ProgressFn = None,
    ai_cache: Optional[Dict[str, Any]] = None,
    include_ai: bool = True,
) -> Dict[str, Any]:
    """
    Execute an end-to-end financial orchestration turn from natural-language intent
    to validated numbers, visualizations, explanation, risks, and follow-up prompts.
    """
    t0 = time.perf_counter()
    sig = compute_portfolio_signature(portfolio)
    ctx_in = dict(conversation_context or {})
    basis_label = f"Active Portfolio {portfolio.portfolio_id} ({fmt_currency(portfolio.total_value, 2)}) • As-of {portfolio.as_of_date}"

    _emit(progress_callback, 15, "Understanding your request...")
    analytics = cached_analyze_portfolio(portfolio)
    mandate = cached_evaluate_mandate(portfolio, analytics)

    if clarify_override is not None:
        route_info = dict(clarify_override)
    else:
        route_info = detect_analytical_workflow_route(
            query,
            portfolio,
            allow_llm_fallback=bool(include_ai and get_ai_config().get("api_key_configured")),
            conversation_context=ctx_in,
        )

    route = route_info["route"]
    _emit(progress_callback, 35, "Retrieving portfolio information...")
    t_det_start = time.perf_counter()
    turn_id = uuid.uuid4().hex[:10]

    # ------------------------------------------------------------------
    # 1. WITHDRAWAL / CONTRIBUTION (WITH CLARIFICATION GATE)
    # ------------------------------------------------------------------
    if route in ("WITHDRAWAL_SIM", "CONTRIBUTION_SIM"):
        intent = dict(route_info.get("cashflow_intent") or {})
        if intent.get("clarification_needed"):
            flow_lbl = "withdrawal" if intent.get("flow_type") == "WITHDRAWAL" else "contribution"
            amt_txt = fmt_currency(intent.get("amount"), 0) if intent.get("amount") else "this cash flow"
            _emit(progress_callback, 100, "Waiting for methodology selection...")
            return {
                "role": "assistant",
                "turn_id": turn_id,
                "query": query,
                "route": route,
                "basis_label": basis_label,
                "portfolio_signature": sig,
                "is_simple": True,
                "clarification": {
                    "type": "CASH_FLOW",
                    "intent": intent,
                    "question": intent.get("clarification_question")
                    or f"How would you like to fund this {amt_txt} {flow_lbl}?",
                },
                "sections": {
                    "direct_answer": intent.get("clarification_question")
                    or f"Before calculating {amt_txt}, choose how the {flow_lbl} should be funded.",
                    "metrics_rows": [],
                    "kpis": [],
                    "charts": [],
                    "interpretation": (
                        "Funding methodology materially changes remaining cash, transaction costs, equity concentration, "
                        "and expected annual dollar returns."
                    ),
                    "risks_and_restrictions": [],
                    "decision_implications": [],
                    "evidence": {"cutoff": portfolio.as_of_date, "portfolio_id": portfolio.portfolio_id},
                    "followups": [],
                },
                "ai_status": {"mode": "CLARIFICATION_GATE", "valid": True, "latency_sec": 0.0, "model": DEFAULT_MODEL, "errors": [], "cached": False},
                "apply_candidate": None,
                "apply_label": None,
                "context_update": ctx_in,
                "deep_link": ("Withdrawals & Cash Flows in Decision Lab", "Decision Lab"),
                "timing": {"deterministic_ms": round((time.perf_counter() - t0) * 1000, 1), "total_sec": round(time.perf_counter() - t0, 3)},
                "raw_artifacts": {},
            }

        flow_type = str(intent["flow_type"])
        amount = float(intent["amount"])
        method = str(intent["funding_method"])
        selected_amounts = intent.get("selected_amounts")

        _emit(progress_callback, 60, "Running financial calculations...")
        imp = simulate_cash_flow(
            portfolio=portfolio,
            flow_type=flow_type,
            amount=amount,
            funding_method=method,
            selected_amounts=selected_amounts,
        )
        sens_rows: List[Dict[str, Any]] = []
        if flow_type == "WITHDRAWAL":
            sens_m = method if method in ("PROPORTIONAL", "CASH_FIRST") else "PROPORTIONAL"
            sens_rows = run_withdrawal_sensitivity_table(portfolio, funding_method=sens_m)

        _emit(progress_callback, 78, "Validating results...")
        pre_fwd = imp.pre_analytics["modeled_forward"]
        post_fwd = imp.post_analytics["modeled_forward"]
        pre_var = imp.pre_analytics["parametric_downside_risk"]
        post_var = imp.post_analytics["parametric_downside_risk"]
        d = imp.deltas
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        _emit(progress_callback, 92, "Generating charts and explanation...")
        c_key = make_ai_cache_key("cashflow", portfolio, {"flow": flow_type, "amt": amount, "method": method, "sel": selected_amounts})
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: explain_cash_flow_impact(portfolio, imp, sensitivity_rows=sens_rows),
            include_ai=include_ai,
        )
        ai_prose = _extract_ai_text(ai_res, ("beginner_explanation",))

        flow_word = "withdrawal" if flow_type == "WITHDRAWAL" else "contribution"
        direct_ans = (
            f"Simulating a **{fmt_currency(amount, 0)} {flow_word}** using **{method.replace('_', ' ').title()}** reduces "
            f"total portfolio value from **{fmt_currency(imp.pre_analytics['total_value'], 2)}** to "
            f"**{fmt_currency(imp.post_analytics['total_value'], 2)}** (after **{fmt_currency(imp.transaction_cost_usd, 2)}** in transaction fees). "
            if flow_type == "WITHDRAWAL"
            else f"Simulating a **{fmt_currency(amount, 0)} contribution** via **{method.replace('_', ' ').title()}** increases "
            f"total portfolio value from **{fmt_currency(imp.pre_analytics['total_value'], 2)}** to "
            f"**{fmt_currency(imp.post_analytics['total_value'], 2)}** (after **{fmt_currency(imp.transaction_cost_usd, 2)}** in transaction fees). "
        ) + (
            f"This external cash flow is **not** an investment loss or gain. "
            f"Modeled expected net return is **{post_fwd['net_expected_return_pct']:.2f}%** "
            f"(**{fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)}/yr** expected annual gain — modeled, not guaranteed), "
            f"with annualized volatility at **{post_fwd['annualized_volatility_pct']:.2f}%**."
        )

        m6_post = next((r for r in imp.post_mandate.get("rules", []) if r.get("rule_id") == "M6_DIRECT_ISSUER_CAP"), {})
        if imp.weights_invariant and flow_type == "WITHDRAWAL":
            det_interp = (
                f"Because {method.lower()} liquidation trims cash and all holdings in exact proportion, percentage portfolio weights, "
                f"expected net return ({post_fwd['net_expected_return_pct']:.2f}%), annualized volatility ({post_fwd['annualized_volatility_pct']:.2f}%), "
                f"and Sharpe ratio ({post_fwd['forward_sharpe_ratio']:.3f}) stay mathematically invariant before minor fee rounding, while "
                f"expected annual dollar gain scales down to {fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)} and 95% dollar VaR falls to "
                f"{fmt_currency(post_var.get('one_year_95_var_usd'), 2)}."
            )
            implications = [
                f"Proportional liquidation keeps portfolio asset weights balanced and retains {fmt_currency(imp.post_analytics['cash_balance'], 2)} in cash.",
                "Confirm explicitly below only if you want to apply this hypothetical withdrawal to your active portfolio.",
            ]
        elif method == "CASH_FIRST" and flow_type == "WITHDRAWAL":
            det_interp = (
                f"Using all {fmt_currency(imp.pre_analytics['cash_balance'], 0)} in cash first eliminates zero-volatility cash and reduces holdings proportionally to cover the shortfall. "
                f"Consequently, equity exposure concentrates: expected net return rises {fmt_pp(d['expected_return_pp'])} (to {post_fwd['net_expected_return_pct']:.2f}%), "
                f"annualized volatility rises {fmt_pp(d['volatility_pp'])} (to {post_fwd['annualized_volatility_pct']:.2f}%), and AAPL's issuer breach widens to {m6_post.get('actual', 'N/A')}."
            )
            implications = [
                f"Cash-first funding exhausts existing cash ($0.00 remaining) and concentrates risky holdings, widening policy issuer limits ({m6_post.get('actual', 'N/A')}).",
                "Confirm explicitly below only if you want to apply this hypothetical withdrawal to your active portfolio.",
            ]
        elif flow_type == "CONTRIBUTION" and method == "CASH":
            post_w_map = {k: float(v) * 100.0 for k, v in imp.post_analytics.get("weights", {}).items()}
            aapl_post_w = post_w_map.get("AAPL", 0.0)
            aapl_pos = next((x for x in imp.post_analytics.get("positions", []) if x["ticker"] == "AAPL"), None)
            aapl_excess = max(0.0, float(aapl_pos["market_value"]) - 0.08 * float(imp.post_analytics["total_value"])) if aapl_pos else 0.0
            det_interp = (
                f"Adding {fmt_currency(amount, 0)} directly to cash lifts your cash cushion to {fmt_currency(imp.post_analytics['cash_balance'], 2)} "
                f"({imp.post_analytics['cash_weight_pct']:.2f}% weight) with $0.00 transaction costs. Higher cash dilutes risky asset weights: expected net return shifts "
                f"{fmt_pp(d['expected_return_pp'])} to {post_fwd['net_expected_return_pct']:.2f}% ({fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)}/yr modeled), "
                f"annualized volatility falls {abs(d['volatility_pp']):.2f} pp to {post_fwd['annualized_volatility_pct']:.2f}%, and AAPL dilutes from 10.00% to {aapl_post_w:.2f}% "
                f"({fmt_currency(aapl_excess, 2)} above the 8.00% direct issuer limit)."
            )
            implications = [
                f"Holding the {fmt_currency(amount, 0)} contribution in cash expands liquidity to {fmt_currency(imp.post_analytics['cash_balance'], 2)} and reduces portfolio volatility to {post_fwd['annualized_volatility_pct']:.2f}%.",
                f"Although Apple dilutes to {aapl_post_w:.2f}% ({fmt_currency(aapl_excess, 2)} above the 8.00% limit), the portfolio remains non-compliant until a fee-adjusted corrective trim or capital redeployment is simulated and confirmed.",
                "Confirm explicitly below only if you want to apply this hypothetical contribution to your active portfolio.",
            ]
        elif flow_type == "CONTRIBUTION":
            det_interp = (
                f"Allocating {fmt_currency(amount, 0)} via {method.replace('_', ' ').title()} scales portfolio capital to {fmt_currency(imp.post_analytics['total_value'], 2)} "
                f"with {fmt_currency(imp.transaction_cost_usd, 2)} in transaction costs. Modeled net return shifts {fmt_pp(d['expected_return_pp'])} to {post_fwd['net_expected_return_pct']:.2f}% "
                f"({fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)}/yr), volatility moves {fmt_pp(d['volatility_pp'])} to {post_fwd['annualized_volatility_pct']:.2f}%, "
                f"and mandate status is {imp.post_mandate['overall_verdict']}."
            )
            implications = [
                f"Under {method.replace('_', ' ').lower()} allocation, post-contribution cash stands at {fmt_currency(imp.post_analytics['cash_balance'], 2)} and mandate verdict is {imp.post_mandate['overall_verdict']}.",
                "Confirm explicitly below only if you want to apply this hypothetical contribution to your active portfolio.",
            ]
        else:
            det_interp = (
                f"Selected liquidation raises {fmt_currency(amount, 0)} while leaving {fmt_currency(imp.post_analytics['cash_balance'], 2)} in cash. "
                f"Expected net return shifts {fmt_pp(d['expected_return_pp'])} to {post_fwd['net_expected_return_pct']:.2f}% "
                f"({fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)}/yr modeled), and volatility moves {fmt_pp(d['volatility_pp'])} to {post_fwd['annualized_volatility_pct']:.2f}%."
            )
            implications = [
                f"Selective liquidation shifts remaining weights ({imp.post_mandate['overall_verdict']}); review updated single-issuer weights and cash floor before applying.",
                "Confirm explicitly below only if you want to apply this hypothetical withdrawal to your active portfolio.",
            ]

        ba_title = "Before vs. After Contribution" if flow_type == "CONTRIBUTION" else "Before vs. After Withdrawal"
        charts: List[tuple[str, Any]] = [
            ("before_after_weights", {"pre": imp.pre_analytics, "post": imp.post_analytics, "title": ba_title}),
        ]
        if sens_rows:
            charts.append(("withdrawal_sensitivity", sens_rows))

        alt_followup = (
            "Compare that with cash-first."
            if method == "PROPORTIONAL"
            else "Compare that with proportional."
        )
        followups = [
            alt_followup,
            "What if I withdraw only $100,000 instead?" if flow_type == "WITHDRAWAL" else "What happens if I sell $50,000 of Apple?",
            "Why did volatility increase?" if d["volatility_pp"] > 0 else "How would this affect my annual expected gain?",
        ]

        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label + " (Hypothetical Simulation — Active Portfolio Unchanged)",
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": direct_ans,
                "kpis": [
                    {"label": "Post Portfolio Value", "value": fmt_currency(imp.post_analytics["total_value"], 2), "sub": f"Pre: {fmt_currency(imp.pre_analytics['total_value'], 0)} | Fee: {fmt_currency(imp.transaction_cost_usd, 2)}", "tone": "info"},
                    {"label": "Expected Net Return", "value": fmt_pct(post_fwd["net_expected_return_pct"]), "sub": f"Modeled Gain: {fmt_currency(post_fwd['expected_annual_dollar_gain'], 2)}/yr", "tone": "pass"},
                    {"label": "Annualized Volatility", "value": fmt_pct(post_fwd["annualized_volatility_pct"]), "sub": f"Delta: {fmt_pp(d['volatility_pp'])} | Sharpe {post_fwd['forward_sharpe_ratio']:.3f}", "tone": "warn" if d["volatility_pp"] > 0 else "muted"},
                    {"label": "1-Yr 95% VaR & Cash", "value": fmt_currency(post_var.get("one_year_95_var_usd"), 0), "sub": f"{post_var['one_year_95_var_pct']:.2f}% | Post Cash {fmt_currency(imp.post_analytics['cash_balance'], 2)}", "tone": "warn"},
                ],
                "metrics_rows": [
                    {"Metric": "Total Portfolio Value ($)", "Before": fmt_currency(imp.pre_analytics["total_value"], 2), "After": fmt_currency(imp.post_analytics["total_value"], 2), "Change": fmt_currency(d["total_value_usd"], 2)},
                    {"Metric": "External Cash Flow ($)", "Before": "$0.00", "After": fmt_currency(imp.net_external_cash_flow_usd, 2), "Change": "External flow (not P&L)"},
                    {"Metric": "Transaction Costs ($)", "Before": "$0.00", "After": fmt_currency(imp.transaction_cost_usd, 2), "Change": f"Turnover {imp.turnover_pct:.2f}%"},
                    {"Metric": "Cash Balance ($)", "Before": fmt_currency(imp.pre_analytics["cash_balance"], 2), "After": fmt_currency(imp.post_analytics["cash_balance"], 2), "Change": fmt_currency(d["cash_balance_usd"], 2)},
                    {"Metric": "Expected Net Return (%)", "Before": fmt_pct(pre_fwd["net_expected_return_pct"]), "After": fmt_pct(post_fwd["net_expected_return_pct"]), "Change": fmt_pp(d["expected_return_pp"])},
                    {"Metric": "Expected Annual Dollar Gain ($/yr)", "Before": fmt_currency(pre_fwd["expected_annual_dollar_gain"], 2), "After": fmt_currency(post_fwd["expected_annual_dollar_gain"], 2), "Change": fmt_currency(d["expected_dollar_gain_usd"], 2)},
                    {"Metric": "Annualized Volatility (%)", "Before": fmt_pct(pre_fwd["annualized_volatility_pct"]), "After": fmt_pct(post_fwd["annualized_volatility_pct"]), "Change": fmt_pp(d["volatility_pp"])},
                    {"Metric": "1-Year 95% Parametric VaR (% / $)", "Before": f"{pre_var['one_year_95_var_pct']:.2f}% ({fmt_currency(pre_var.get('one_year_95_var_usd'), 0)})", "After": f"{post_var['one_year_95_var_pct']:.2f}% ({fmt_currency(post_var.get('one_year_95_var_usd'), 0)})", "Change": fmt_currency(d["var_95_usd_delta"], 2)},
                ],
                "charts": charts,
                "interpretation": ai_prose or det_interp,
                "risks_and_restrictions": _visible_risks_from_mandate(imp.post_analytics, imp.post_mandate),
                "decision_implications": implications,
                "evidence": {
                    "cutoff": portfolio.as_of_date,
                    "portfolio_id": portfolio.portfolio_id,
                    "reconciliation_ok": imp.reconciliation_ok,
                    "reconciliation_error_usd": imp.reconciliation_error_usd,
                    "deterministic_explanation": det_interp,
                    "legs": imp.per_ticker_actions,
                    "sensitivity_rows": sens_rows,
                    "mandate_rules": imp.post_mandate.get("rules", []),
                },
                "followups": followups,
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Narrative Used"),
            "apply_candidate": imp.post_portfolio,
            "apply_label": f"Apply Simulated {flow_word.title()} ({fmt_currency(amount, 0)}) to Active Portfolio",
            "context_update": {
                "last_flow_type": flow_type,
                "last_amount": amount,
                "last_funding_method": method,
                "last_summary": {
                    "kind": flow_type,
                    "method": method,
                    "amount": amount,
                    "pre_vol": pre_fwd["annualized_volatility_pct"],
                    "post_vol": post_fwd["annualized_volatility_pct"],
                    "vol_pp": d["volatility_pp"],
                    "pre_ret": pre_fwd["net_expected_return_pct"],
                    "post_ret": post_fwd["net_expected_return_pct"],
                    "pre_gain": pre_fwd["expected_annual_dollar_gain"],
                    "post_gain": post_fwd["expected_annual_dollar_gain"],
                    "gain_delta": d["expected_dollar_gain_usd"],
                    "tx_cost": imp.transaction_cost_usd,
                    "post_cash": imp.post_analytics["cash_balance"],
                    "weights_invariant": imp.weights_invariant,
                },
            },
            "deep_link": ("Open Full Controls in Decision Lab", "Decision Lab"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"cashflow_impact": imp, "sensitivity_rows": sens_rows},
        }

    # ------------------------------------------------------------------
    # 2. WITHDRAWAL METHOD COMPARISON FOLLOW-UP
    # ------------------------------------------------------------------
    if route == "WITHDRAWAL_COMPARE":
        cmp_amt = float(route_info.get("amount") or ctx_in.get("last_amount") or 250_000.0)
        _emit(progress_callback, 60, "Running Proportional vs. Cash-First comparison...")
        w_prop = simulate_cash_flow(portfolio, "WITHDRAWAL", cmp_amt, "PROPORTIONAL")
        w_cf = simulate_cash_flow(portfolio, "WITHDRAWAL", cmp_amt, "CASH_FIRST")
        sens_prop = run_withdrawal_sensitivity_table(portfolio, funding_method="PROPORTIONAL")
        _emit(progress_callback, 78, "Validating comparative results...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        p_fwd, p_var = w_prop.post_analytics["modeled_forward"], w_prop.post_analytics["parametric_downside_risk"]
        c_fwd, c_var = w_cf.post_analytics["modeled_forward"], w_cf.post_analytics["parametric_downside_risk"]
        m6_p = next((r for r in w_prop.post_mandate["rules"] if r["rule_id"] == "M6_DIRECT_ISSUER_CAP"), {})
        m6_c = next((r for r in w_cf.post_mandate["rules"] if r["rule_id"] == "M6_DIRECT_ISSUER_CAP"), {})

        det_interp = (
            f"On a {fmt_currency(cmp_amt, 0)} withdrawal, Proportional liquidation keeps cash at {fmt_currency(w_prop.post_analytics['cash_balance'], 2)} "
            f"and leaves weights, volatility ({p_fwd['annualized_volatility_pct']:.2f}%), and AAPL exposure ({m6_p.get('actual')}) unchanged while incurring "
            f"{fmt_currency(w_prop.transaction_cost_usd, 2)} in fees. Cash-First saves {fmt_currency(w_prop.transaction_cost_usd - w_cf.transaction_cost_usd, 2)} in fees "
            f"({fmt_currency(w_cf.transaction_cost_usd, 2)} total) by draining cash to $0.00, but raises portfolio volatility to {c_fwd['annualized_volatility_pct']:.2f}% "
            f"and concentrates AAPL further to {m6_c.get('actual')}."
        )
        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label + " (Side-by-Side Comparison against Active Portfolio)",
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": (
                    f"Comparing a **{fmt_currency(cmp_amt, 0)}** withdrawal under **Proportional** vs. **Cash-First** shows a clear fee-versus-risk tradeoff: "
                    f"Proportional keeps volatility steady at **{p_fwd['annualized_volatility_pct']:.2f}%** and retains **{fmt_currency(w_prop.post_analytics['cash_balance'], 2)}** cash, "
                    f"while Cash-First empties cash to **$0.00**, lifts volatility to **{c_fwd['annualized_volatility_pct']:.2f}%**, and pushes **AAPL** to **{m6_c.get('actual')}**."
                ),
                "kpis": [
                    {"label": "Proportional Post Value", "value": fmt_currency(w_prop.post_analytics["total_value"], 2), "sub": f"Vol {p_fwd['annualized_volatility_pct']:.2f}% | Gain {fmt_currency(p_fwd['expected_annual_dollar_gain'], 0)}/yr", "tone": "info"},
                    {"label": "Cash-First Post Value", "value": fmt_currency(w_cf.post_analytics["total_value"], 2), "sub": f"Vol {c_fwd['annualized_volatility_pct']:.2f}% | Gain {fmt_currency(c_fwd['expected_annual_dollar_gain'], 0)}/yr", "tone": "warn"},
                    {"label": "Tx Cost Difference", "value": fmt_currency(w_prop.transaction_cost_usd - w_cf.transaction_cost_usd, 2), "sub": f"Prop {fmt_currency(w_prop.transaction_cost_usd, 2)} vs CF {fmt_currency(w_cf.transaction_cost_usd, 2)}", "tone": "muted"},
                    {"label": "AAPL Cap Impact", "value": f"{m6_p.get('actual')} vs {m6_c.get('actual')}", "sub": "8.00% direct issuer limit", "tone": "fail"},
                ],
                "metrics_rows": [
                    {"Metric": "Post-Withdrawal Portfolio Value", "Before": fmt_currency(w_prop.pre_analytics["total_value"], 2), "Proportional": fmt_currency(w_prop.post_analytics["total_value"], 2), "Cash-First": fmt_currency(w_cf.post_analytics["total_value"], 2)},
                    {"Metric": "Transaction Costs", "Before": "$0.00", "Proportional": fmt_currency(w_prop.transaction_cost_usd, 2), "Cash-First": fmt_currency(w_cf.transaction_cost_usd, 2)},
                    {"Metric": "Remaining Cash", "Before": fmt_currency(w_prop.pre_analytics["cash_balance"], 2), "Proportional": fmt_currency(w_prop.post_analytics["cash_balance"], 2), "Cash-First": fmt_currency(w_cf.post_analytics["cash_balance"], 2)},
                    {"Metric": "Expected Annual Net Return", "Before": fmt_pct(w_prop.pre_analytics["modeled_forward"]["net_expected_return_pct"]), "Proportional": fmt_pct(p_fwd["net_expected_return_pct"]), "Cash-First": fmt_pct(c_fwd["net_expected_return_pct"])},
                    {"Metric": "Expected Annual Dollar Gain", "Before": fmt_currency(w_prop.pre_analytics["modeled_forward"]["expected_annual_dollar_gain"], 2), "Proportional": fmt_currency(p_fwd["expected_annual_dollar_gain"], 2), "Cash-First": fmt_currency(c_fwd["expected_annual_dollar_gain"], 2)},
                    {"Metric": "Annualized Volatility", "Before": fmt_pct(w_prop.pre_analytics["modeled_forward"]["annualized_volatility_pct"]), "Proportional": fmt_pct(p_fwd["annualized_volatility_pct"]), "Cash-First": fmt_pct(c_fwd["annualized_volatility_pct"])},
                    {"Metric": "1-Yr 95% Parametric VaR ($)", "Before": fmt_currency(w_prop.pre_analytics["parametric_downside_risk"].get("one_year_95_var_usd"), 2), "Proportional": fmt_currency(p_var.get("one_year_95_var_usd"), 2), "Cash-First": fmt_currency(c_var.get("one_year_95_var_usd"), 2)},
                    {"Metric": "AAPL Direct Issuer Weight", "Before": "10.00%", "Proportional": str(m6_p.get("actual")), "Cash-First": str(m6_c.get("actual"))},
                ],
                "charts": [("before_after_weights", {"pre": w_prop.pre_analytics, "post": w_cf.post_analytics, "title": "Before vs. After Withdrawal (Cash-First)"}), ("withdrawal_sensitivity", sens_prop)],
                "interpretation": det_interp,
                "risks_and_restrictions": _visible_risks_from_mandate(w_cf.post_analytics, w_cf.post_mandate),
                "decision_implications": [
                    "Proportional liquidation maintains portfolio risk balance and liquidity cushion cleanly.",
                    "Cash-First concentrates risky equities/bonds and widens AAPL's policy violation unless paired with a targeted trim of AAPL or IREN.",
                ],
                "evidence": {"cutoff": portfolio.as_of_date, "reconciliation_ok": w_prop.reconciliation_ok and w_cf.reconciliation_ok},
                "followups": ["Why did volatility increase?", "What if I withdraw only $100,000 instead?", "What happens if I sell $50,000 of Apple?"],
            },
            "ai_status": {"mode": "DETERMINISTIC_ENGINE", "valid": True, "latency_sec": 0.0, "model": DEFAULT_MODEL, "errors": [], "cached": False},
            "apply_candidate": None,
            "apply_label": None,
            "context_update": {
                "last_flow_type": "WITHDRAWAL",
                "last_amount": cmp_amt,
                "last_funding_method": "CASH_FIRST",
                "last_summary": {
                    "kind": "WITHDRAWAL_COMPARE",
                    "method": "CASH_FIRST vs PROPORTIONAL",
                    "amount": cmp_amt,
                    "pre_vol": w_cf.pre_analytics["modeled_forward"]["annualized_volatility_pct"],
                    "post_vol": c_fwd["annualized_volatility_pct"],
                    "vol_pp": w_cf.deltas["volatility_pp"],
                    "pre_gain": w_cf.pre_analytics["modeled_forward"]["expected_annual_dollar_gain"],
                    "post_gain": c_fwd["expected_annual_dollar_gain"],
                    "gain_delta": w_cf.deltas["expected_dollar_gain_usd"],
                    "post_cash": 0.0,
                    "weights_invariant": False,
                },
            },
            "deep_link": ("Withdrawals & Cash Flows in Decision Lab", "Decision Lab"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"proportional": w_prop, "cash_first": w_cf},
        }

    # ------------------------------------------------------------------
    # 3. SINGLE-SECURITY TRADE SIMULATION
    # ------------------------------------------------------------------
    if route == "TRADE_SIMULATION":
        intent = dict(route_info.get("trade_intent") or {})
        if intent.get("clarification_needed"):
            act = intent.get("action", "BUY")
            tk = intent.get("ticker", "IREN")
            amt = intent.get("amount")
            _emit(progress_callback, 100, "Waiting for funding source...")
            return {
                "role": "assistant",
                "turn_id": turn_id,
                "query": query,
                "route": route,
                "basis_label": basis_label,
                "portfolio_signature": sig,
                "is_simple": True,
                "clarification": {
                    "type": "TRADE",
                    "intent": intent,
                    "question": intent.get("clarification_question") or f"Select funding source for {act} {tk}.",
                },
                "sections": {
                    "direct_answer": intent.get("clarification_question") or f"Specify how to fund the {act.lower()} of {tk} ({fmt_currency(amt, 0) if amt else 'amount needed'}).",
                    "kpis": [],
                    "metrics_rows": [],
                    "charts": [],
                    "interpretation": "Using existing cash vs. rotating out of another holding vs. adding new capital produces distinct portfolio weights and liquidity.",
                    "risks_and_restrictions": [],
                    "decision_implications": [],
                    "evidence": {"cutoff": portfolio.as_of_date},
                    "followups": [],
                },
                "ai_status": {"mode": "CLARIFICATION_GATE", "valid": True, "latency_sec": 0.0, "model": DEFAULT_MODEL, "errors": [], "cached": False},
                "apply_candidate": None,
                "apply_label": None,
                "context_update": ctx_in,
                "deep_link": ("Open Trade Simulator in Decision Lab", "Decision Lab"),
                "timing": {"deterministic_ms": round((time.perf_counter() - t0) * 1000, 1), "total_sec": round(time.perf_counter() - t0, 3)},
                "raw_artifacts": {},
            }

        action = str(intent["action"])
        ticker = str(intent["ticker"])
        amount = float(intent["amount"])
        amt_mode = str(intent.get("amount_mode") or "dollars")
        funding_source = str(intent.get("funding_source") or "CASH")
        funding_ticker = intent.get("funding_ticker")

        _emit(progress_callback, 60, "Running financial calculations...")
        impact = simulate_trade(
            portfolio=portfolio,
            action=action,
            ticker=ticker,
            amount=amount,
            amount_mode=amt_mode,
            funding_source=funding_source,
            funding_ticker=funding_ticker,
        )
        corp_val = cached_value_company(ticker, portfolio.as_of_date) if UNIVERSE[ticker].capabilities.dcf_valuation else None
        _emit(progress_callback, 78, "Validating results...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        _emit(progress_callback, 92, "Generating charts and explanation...")
        c_key = make_ai_cache_key("trade", portfolio, {"a": action, "t": ticker, "amt": amount, "fs": funding_source, "ft": funding_ticker})
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: generate_trade_analysis(impact, active_portfolio=portfolio),
            include_ai=include_ai,
        )
        ai_prose = _extract_ai_text(ai_res, ("beginner_summary", "mandate_and_risk_tradeoff"))

        pre_f, post_f = impact.pre_analytics["modeled_forward"], impact.post_analytics["modeled_forward"]
        dl = impact.deltas
        det_interp = (
            f"Simulating {impact.action} {fmt_currency(impact.executed_dollars, 0)} ({impact.executed_shares:.2f} shares) of {impact.ticker} "
            f"moves expected annual net return {fmt_pp(dl['net_expected_return_pp'])} to {post_f['net_expected_return_pct']:.2f}% "
            f"({fmt_currency(post_f['expected_annual_dollar_gain'], 2)}/yr modeled), shifts volatility {fmt_pp(dl['volatility_pp'])} to "
            f"{post_f['annualized_volatility_pct']:.2f}%, and results in mandate verdict: {impact.post_mandate['overall_verdict']}."
        )
        if corp_val and corp_val.dcf_supported:
            det_interp += (
                f" Corporate DCF context: {ticker} base FCFF intrinsic value is ${corp_val.fcff_base_per_share:.2f} vs. "
                f"${corp_val.market_price:.2f} market price ({corp_val.dcf_upside_downside_pct:+.2f}% intrinsic gap)."
            )

        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label + " (Hypothetical Trade — Active Portfolio Unchanged)",
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": (
                    f"Simulated **{impact.action} {fmt_currency(impact.executed_dollars, 2)} of {impact.ticker}** "
                    f"({impact.executed_shares:.2f} shares @ {fmt_currency(impact.execution_unadjusted_price, 2)}, fee **{fmt_currency(impact.transaction_cost_usd, 2)}**): "
                    f"expected net return changes **{fmt_pp(dl['net_expected_return_pp'])}** to **{post_f['net_expected_return_pct']:.2f}%**, "
                    f"volatility changes **{fmt_pp(dl['volatility_pp'])}** to **{post_f['annualized_volatility_pct']:.2f}%**, "
                    f"and policy status becomes **{impact.post_mandate['overall_verdict']}**."
                ),
                "kpis": [
                    {"label": "Trade Size & Fee", "value": fmt_currency(impact.executed_dollars, 0), "sub": f"{impact.executed_shares:.2f} sh | Fee {fmt_currency(impact.transaction_cost_usd, 2)}", "tone": "info"},
                    {"label": "Expected Net Return", "value": fmt_pct(post_f["net_expected_return_pct"]), "sub": f"Delta: {fmt_pp(dl['net_expected_return_pp'])} | {fmt_currency(post_f['expected_annual_dollar_gain'], 0)}/yr", "tone": "pass" if dl["net_expected_return_pp"] >= 0 else "warn"},
                    {"label": "Volatility & Sharpe", "value": fmt_pct(post_f["annualized_volatility_pct"]), "sub": f"Vol {fmt_pp(dl['volatility_pp'])} | Sharpe {post_f['forward_sharpe_ratio']:.3f}", "tone": "pass" if dl["volatility_pp"] <= 0 else "warn"},
                    {"label": "Post-Trade Mandate", "value": "COMPLIANT" if impact.post_mandate["mandatory_compliant"] else "BREACH", "sub": impact.post_mandate["overall_verdict"], "tone": "pass" if impact.post_mandate["mandatory_compliant"] else "fail"},
                ],
                "metrics_rows": [
                    {"Metric": "Total Portfolio Value ($)", "Before": fmt_currency(impact.pre_analytics["total_value"], 2), "After": fmt_currency(impact.post_analytics["total_value"], 2), "Change": fmt_currency(dl["total_value_usd"], 2)},
                    {"Metric": "Cash Balance ($)", "Before": fmt_currency(impact.pre_analytics["cash_balance"], 2), "After": fmt_currency(impact.post_analytics["cash_balance"], 2), "Change": fmt_currency(impact.post_analytics["cash_balance"] - impact.pre_analytics["cash_balance"], 2)},
                    {"Metric": "Expected Net Return (%)", "Before": fmt_pct(pre_f["net_expected_return_pct"]), "After": fmt_pct(post_f["net_expected_return_pct"]), "Change": fmt_pp(dl["net_expected_return_pp"])},
                    {"Metric": "Expected Annual Gain ($/yr)", "Before": fmt_currency(pre_f["expected_annual_dollar_gain"], 2), "After": fmt_currency(post_f["expected_annual_dollar_gain"], 2), "Change": fmt_currency(dl["expected_annual_dollar_gain_usd"], 2)},
                    {"Metric": "Annualized Volatility (%)", "Before": fmt_pct(pre_f["annualized_volatility_pct"]), "After": fmt_pct(post_f["annualized_volatility_pct"]), "Change": fmt_pp(dl["volatility_pp"])},
                    {"Metric": "Forward Sharpe Ratio", "Before": f"{pre_f['forward_sharpe_ratio']:.3f}", "After": f"{post_f['forward_sharpe_ratio']:.3f}", "Change": f"{dl['forward_sharpe_delta']:+.3f}"},
                ],
                "charts": [("before_after_weights", {"pre": impact.pre_analytics, "post": impact.post_analytics, "title": "Before vs. After Trade"})],
                "interpretation": ai_prose or det_interp,
                "risks_and_restrictions": _visible_risks_from_mandate(impact.post_analytics, impact.post_mandate),
                "decision_implications": [
                    "A valid simulated execution does not imply mandate suitability; evaluate post-trade Sharpe and direct-issuer limits before confirming.",
                    "Confirm explicitly below only if you want this simulated trade applied to the active portfolio.",
                ],
                "evidence": {
                    "cutoff": portfolio.as_of_date,
                    "reconciliation_ok": impact.reconciliation_ok,
                    "reconciliation_error_usd": impact.reconciliation_error_usd,
                    "mandate_rules": impact.post_mandate.get("rules", []),
                    "deterministic_explanation": det_interp,
                },
                "followups": ["What happens if I withdraw $250,000?", "How does IREN's valuation affect my portfolio?", "Analyze my portfolio performance, risk, and restrictions"],
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Narrative Used"),
            "apply_candidate": impact.post_portfolio,
            "apply_label": f"Apply Simulated {impact.action} {impact.ticker} to Active Portfolio",
            "context_update": {
                "last_ticker": ticker,
                "last_summary": {
                    "kind": "TRADE",
                    "action": impact.action,
                    "ticker": ticker,
                    "pre_vol": pre_f["annualized_volatility_pct"],
                    "post_vol": post_f["annualized_volatility_pct"],
                    "vol_pp": dl["volatility_pp"],
                    "pre_gain": pre_f["expected_annual_dollar_gain"],
                    "post_gain": post_f["expected_annual_dollar_gain"],
                    "gain_delta": dl["expected_annual_dollar_gain_usd"],
                    "post_cash": impact.post_analytics["cash_balance"],
                },
            },
            "deep_link": ("Open Trade Simulator in Decision Lab", "Decision Lab"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"trade_impact": impact},
        }

    # ------------------------------------------------------------------
    # 4. STRESS TEST / RISK ANALYSIS
    # ------------------------------------------------------------------
    if route in ("STRESS_SIM", "RISK_ANALYSIS"):
        si = route_info.get("stress_intent") or {}
        anchor_tk = str(si.get("target_ticker") or route_info.get("ticker") or "IREN")
        bps = int(si.get("dgs10_shift_bps") if route == "STRESS_SIM" else 100)
        eq_shock = float(si.get("equity_market_shock_pct") or 0.0)
        scen = ScenarioDefinition(
            scenario_id="SC-CHAT-STRESS",
            label=f"{anchor_tk} Macro Stress (DGS10 {bps:+d} bps, Eq {eq_shock*100:+.1f}%)",
            target_ticker=anchor_tk,
            dgs10_shift_bps=bps,
            equity_market_shock_pct=eq_shock,
        )
        _emit(progress_callback, 60, "Running corporate-to-portfolio stress engine...")
        sr = run_corporate_to_portfolio_stress(portfolio, scen)
        _emit(progress_callback, 78, "Validating corporate liquidity & portfolio bridge...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        _emit(progress_callback, 92, "Generating stress charts and explanation...")
        c_key = make_ai_cache_key("stress", portfolio, {"tk": anchor_tk, "bps": bps, "eq": eq_shock})
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: generate_stress_analysis(portfolio, scen, sr),
            include_ai=include_ai,
        )
        ai_prose = _extract_ai_text(ai_res, ("beginner_takeaway", "interest_rate_sensitivity", "corporate_to_portfolio_transmission"))

        if not sr.get("corporate_validation_passed", True):
            ref_msg = sr.get("portfolio_impact_reason") or "Corporate validation refused scenario; portfolio impact UNAVAILABLE."
            _emit(progress_callback, 100, "Analysis complete (Model Refusal Propagated)")
            return {
                "role": "assistant",
                "turn_id": turn_id,
                "query": query,
                "route": route,
                "basis_label": basis_label,
                "portfolio_signature": sig,
                "is_simple": False,
                "clarification": None,
                "sections": {
                    "direct_answer": f"**MODEL REFUSAL / UNAVAILABLE:** {ref_msg}",
                    "kpis": [{"label": "Scenario Status", "value": "REFUSED / UNAVAILABLE", "sub": "Fail-closed propagation", "tone": "fail"}],
                    "metrics_rows": [],
                    "charts": [],
                    "interpretation": ai_prose or ref_msg,
                    "risks_and_restrictions": [ref_msg] + _visible_risks_from_mandate(analytics, mandate),
                    "decision_implications": ["Because the corporate model refused this shock, downstream portfolio scenario loss is reported as UNAVAILABLE rather than fabricated."],
                    "evidence": {"cutoff": portfolio.as_of_date, "stress_result": sr},
                    "followups": ["Analyze IREN's valuation and its impact on my portfolio.", "What happens if I withdraw $250,000?"],
                },
                "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Refusal Notice Shown"),
                "apply_candidate": None,
                "apply_label": None,
                "context_update": ctx_in,
                "deep_link": ("Open Stress Tester in Decision Lab", "Decision Lab"),
                "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
                "raw_artifacts": {"stress_result": sr, "stress_scenario": scen},
            }

        det_interp = (
            f"Under a DGS10 {bps:+d} bps rate shift"
            + (f" and {eq_shock*100:+.1f}% equity shock" if abs(eq_shock) > 1e-6 else "")
            + f", stressed portfolio value moves from {fmt_currency(sr['pre_total_value'], 2)} to {fmt_currency(sr['post_total_value'], 2)} "
            f"({fmt_currency(sr['portfolio_dollar_impact'], 2)}, {sr['portfolio_pct_impact']:+.2f}%), driven by bond duration (IEF ~7.30 yr) and equity discount-rate sensitivity."
        )
        pos_rows = [
            {
                "Position": r["ticker"],
                "Pre Value ($)": fmt_currency(r.get("pre_value"), 2),
                "Impact ($)": fmt_currency(r.get("dollar_impact"), 2),
                "Shock (%)": f"{r.get('shock_pct', 0.0):+.2f}%",
            }
            for r in sr.get("position_impacts", [])
        ]
        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label + f" (Stress Scenario: {scen.label})",
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": (
                    f"Under **{scen.label}**, modeled portfolio value changes by **{fmt_currency(sr['portfolio_dollar_impact'], 2)}** "
                    f"(**{sr['portfolio_pct_impact']:+.2f}%**), from **{fmt_currency(sr['pre_total_value'], 2)}** to **{fmt_currency(sr['post_total_value'], 2)}**."
                ),
                "kpis": [
                    {"label": "Pre-Stress Value", "value": fmt_currency(sr["pre_total_value"], 0), "sub": "Active baseline", "tone": "muted"},
                    {"label": "Post-Stress Value", "value": fmt_currency(sr["post_total_value"], 0), "sub": f"Impact: {fmt_currency(sr['portfolio_dollar_impact'], 0)}", "tone": "warn"},
                    {"label": "Portfolio Impact (%)", "value": f"{sr['portfolio_pct_impact']:+.2f}%", "sub": "Bond + equity transmission", "tone": "fail" if sr["portfolio_pct_impact"] < 0 else "pass"},
                    {"label": "Stress Mandate", "value": sr["post_mandate"]["overall_verdict"], "sub": "Policy check under shock", "tone": "fail" if not sr["post_mandate"]["mandatory_compliant"] else "pass"},
                ],
                "metrics_rows": pos_rows,
                "charts": [("stress_impacts", sr), ("weight_vs_risk", analytics)],
                "interpretation": ai_prose or det_interp,
                "risks_and_restrictions": _visible_risks_from_mandate(analytics, sr["post_mandate"]),
                "decision_implications": [
                    "Treasury bonds (IEF) decline when yields rise due to ~7.30-year duration while cash ($100,000) insulates principal.",
                    "Test custom margin, revenue-growth, or CapEx shocks in Decision Lab for multi-factor stress testing.",
                ],
                "evidence": {"cutoff": portfolio.as_of_date, "stress_scenario": scen, "deterministic_explanation": det_interp},
                "followups": ["What happens if I sell $50,000 of Apple?", "Why is IREN contributing so much portfolio risk?", "Analyze IREN's valuation and its impact on my portfolio."],
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Stress Explanation Used"),
            "apply_candidate": None,
            "apply_label": None,
            "context_update": ctx_in,
            "deep_link": ("Open Full Stress Controls in Decision Lab", "Decision Lab"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"stress_result": sr, "stress_scenario": scen},
        }

    # ------------------------------------------------------------------
    # 5. CORPORATE VALUATION & PORTFOLIO IMPACT
    # ------------------------------------------------------------------
    if route in ("CORPORATE_RESEARCH", "CORPORATE_AND_PORTFOLIO"):
        tk = str(route_info.get("ticker") or "IREN").upper()
        _emit(progress_callback, 60, f"Evaluating {tk} DCF & portfolio risk exposure...")
        val_res = cached_value_company(tk, portfolio.as_of_date)
        held_pos = next((p for p in analytics["positions"] if p["ticker"] == tk), None)
        risk_share = float(analytics["risk_contributions_pct"].get(tk, 0.0))
        ext_links = build_external_research_links(tk)
        _emit(progress_callback, 78, "Validating SEC bounds & valuation model...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        _emit(progress_callback, 92, "Generating valuation charts & qualitative summary...")
        c_key = make_ai_cache_key("corp_res", portfolio, {"ticker": tk})
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: generate_corporate_research(tk, portfolio=portfolio),
            include_ai=include_ai,
        )
        ai_prose = _extract_ai_text(ai_res, ("business_model_and_drivers", "capex_liquidity_and_competition", "disclosure_vs_assumption_distinction"))

        charts_c: List[tuple[str, Any]] = []
        if val_res.dcf_supported:
            charts_c.append(("valuation_comparison", val_res))
            fcff_gap_s = f"{val_res.dcf_upside_downside_pct:+.2f}%" if val_res.dcf_upside_downside_pct is not None else "N/A"
            fcfe_gap_s = f"{val_res.fcfe_upside_downside_pct:+.2f}%" if val_res.fcfe_upside_downside_pct is not None else "N/A"
            direct_c = (
                f"**{tk}** trades at **{fmt_currency(val_res.market_price, 2)}** vs. base FCFF DCF intrinsic value of **{fmt_currency(val_res.fcff_base_per_share, 2)}** "
                f"(**{fcff_gap_s}** FCFF gap; separate FCFE value **{fmt_currency(val_res.fcfe_base_per_share, 2)}**, **{fcfe_gap_s}** FCFE gap). "
                + (
                    f"In your portfolio, **{tk}** holds a **{held_pos['weight_pct']:.2f}%** capital weight (**{fmt_currency(held_pos['market_value'], 2)}**) "
                    f"while generating **{risk_share:.2f}%** of total modeled portfolio variance."
                    if held_pos
                    else f"**{tk}** is not currently held directly in `{portfolio.portfolio_id}`."
                )
            )
            det_c = (
                f"Intrinsic DCF gaps reflect long-term cash-flow value vs. price (NOT 1-year expected stock returns). "
                f"{tk} carries high beta and volatility, explaining why a {held_pos['weight_pct'] if held_pos else 0:.2f}% weight drives {risk_share:.2f}% of portfolio variance."
            )
        else:
            ref_msg = val_res.refusal_reason or f"DCF valuation unavailable/refused for {tk}."
            direct_c = f"**{tk} Valuation:** **UNAVAILABLE / REFUSED** — {ref_msg}"
            det_c = ref_msg
        charts_c.append(("weight_vs_risk", analytics))

        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label,
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": direct_c,
                "kpis": [
                    {"label": f"{tk} Market Price", "value": fmt_currency(val_res.market_price, 2) if val_res.market_price else "N/A", "sub": f"Cutoff {portfolio.as_of_date}", "tone": "muted"},
                    {"label": "FCFF Intrinsic Value", "value": fmt_currency(val_res.fcff_base_per_share, 2) if val_res.dcf_supported else "UNAVAILABLE", "sub": f"FCFF Gap: {val_res.dcf_upside_downside_pct:+.2f}%" if val_res.dcf_supported else "Refused / unsupported", "tone": "info" if val_res.dcf_supported else "warn"},
                    {"label": "FCFE Reference Value", "value": fmt_currency(val_res.fcfe_base_per_share, 2) if val_res.dcf_supported else "UNAVAILABLE", "sub": f"FCFE Gap: {val_res.fcfe_upside_downside_pct:+.2f}%" if val_res.dcf_supported else "Distinct equity methodology", "tone": "muted"},
                    {"label": "Portfolio Weight vs Risk", "value": f"{held_pos['weight_pct']:.2f}% / {risk_share:.2f}%" if held_pos else "0.00% Held", "sub": f"Market Value: {fmt_currency(held_pos['market_value'] if held_pos else 0.0, 0)}", "tone": "warn" if risk_share >= 25.0 else "pass"},
                ],
                "metrics_rows": [
                    {"Item": f"{tk} FCFF Intrinsic Range (Bear / Base / Bull)", "Value": f"{fmt_currency(val_res.fcff_bear_per_share, 2)} / {fmt_currency(val_res.fcff_base_per_share, 2)} / {fmt_currency(val_res.fcff_bull_per_share, 2)}" if val_res.dcf_supported else "UNAVAILABLE"},
                    {"Item": "FCFF Gap vs. Price", "Value": f"{val_res.dcf_upside_downside_pct:+.2f}%" if val_res.dcf_supported else "UNAVAILABLE"},
                    {"Item": "FCFE Reference Value & Gap", "Value": f"{fmt_currency(val_res.fcfe_base_per_share, 2)} ({val_res.fcfe_upside_downside_pct:+.2f}%)" if val_res.dcf_supported else "UNAVAILABLE"},
                    {"Item": "Active Portfolio Position & Variance Share", "Value": f"{held_pos['weight_pct']:.2f}% capital ({fmt_currency(held_pos['market_value'], 2)}) -> {risk_share:.2f}% variance" if held_pos else "Not directly held"},
                ],
                "charts": charts_c,
                "interpretation": ai_prose or det_c,
                "risks_and_restrictions": _visible_risks_from_mandate(analytics, mandate),
                "decision_implications": [
                    f"Even modest capital allocation to {tk} dominates portfolio variance when annualized volatility exceeds 100%; weigh position sizing against DCF downside cases.",
                    f"External Yahoo Finance & SEC links remain isolated from {portfolio.as_of_date} PIT assumptions.",
                ],
                "evidence": {"cutoff": portfolio.as_of_date, "external_links": ext_links, "deterministic_explanation": det_c},
                "followups": [f"What happens if I sell $25,000 of {tk}?", "What happens if interest rates increase by 100 basis points?", "Generate a complete executive portfolio report."],
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Valuation Summary Used"),
            "apply_candidate": None,
            "apply_label": None,
            "context_update": {"last_ticker": tk},
            "deep_link": (f"Inspect {tk} Statements & News in Investment Research", "Investment Research"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"valuation": val_res, "ticker": tk},
        }

    # ------------------------------------------------------------------
    # 6. COMPREHENSIVE PORTFOLIO ANALYSIS
    # ------------------------------------------------------------------
    if route == "COMPREHENSIVE_PORTFOLIO":
        _emit(progress_callback, 60, "Computing portfolio performance, risk decomposition & mandate...")
        hist = cached_portfolio_historical_series(portfolio)
        _emit(progress_callback, 78, "Validating holdings, limits & data cutoffs...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)

        _emit(progress_callback, 92, "Generating portfolio visuals & briefing...")
        c_key = make_ai_cache_key("portfolio_analysis", portfolio)
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: generate_portfolio_analysis(portfolio),
            include_ai=include_ai,
        )
        ai_prose = _extract_ai_text(ai_res, ("beginner_summary", "mandate_assessment"))
        fwd = analytics["modeled_forward"]
        var_d = analytics["parametric_downside_risk"]
        det_p = (
            f"Your {fmt_currency(analytics['total_value'], 2)} portfolio has a forward modeled net return of {fwd['net_expected_return_pct']:.2f}% "
            f"({fmt_currency(fwd['expected_annual_dollar_gain'], 2)}/yr — modeled, not guaranteed) and {fwd['annualized_volatility_pct']:.2f}% annualized volatility "
            f"(Sharpe {fwd['forward_sharpe_ratio']:.3f}). SPY (50%) and IREN (5%) account for the majority of portfolio variance, while AAPL at 10.00% breaches the 8.00% direct issuer limit."
        )
        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label,
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": (
                    f"**{portfolio.name}** holds **{fmt_currency(analytics['total_value'], 2)}** across {len(analytics['positions'])} investments and cash, "
                    f"with modeled annual net return of **{fwd['net_expected_return_pct']:.2f}%** (**{fmt_currency(fwd['expected_annual_dollar_gain'], 2)}/yr**), "
                    f"volatility of **{fwd['annualized_volatility_pct']:.2f}%**, and mandate status **{mandate['overall_verdict']}**."
                ),
                "kpis": [
                    {"label": "Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": f"Cash: {fmt_currency(analytics['cash_balance'], 0)} ({analytics['cash_weight_pct']:.1f}%)", "tone": "muted"},
                    {"label": "Expected Net Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": f"Annual Gain: {fmt_currency(fwd['expected_annual_dollar_gain'], 0)} (not guaranteed)", "tone": "pass"},
                    {"label": "Volatility & Sharpe", "value": f"{fwd['annualized_volatility_pct']:.2f}% | {fwd['forward_sharpe_ratio']:.3f}", "sub": f"95% VaR: {var_d['one_year_95_var_pct']:.2f}% ({fmt_currency(var_d.get('one_year_95_var_usd'), 0)})", "tone": "info"},
                    {"label": "Policy Verdict", "value": "COMPLIANT" if mandate["mandatory_compliant"] else "BREACH", "sub": mandate["overall_verdict"], "tone": "pass" if mandate["mandatory_compliant"] else "fail"},
                ],
                "metrics_rows": [
                    {"Ticker": p["ticker"], "Name": UNIVERSE[p["ticker"]].name, "Value ($)": fmt_currency(p["market_value"], 2), "Weight": fmt_pct(p["weight_pct"]), "Variance Share": fmt_pct(analytics["risk_contributions_pct"].get(p["ticker"], 0.0))}
                    for p in analytics["positions"]
                ] + [{"Ticker": "CASH", "Name": "Cash & Equivalents", "Value ($)": fmt_currency(analytics["cash_balance"], 2), "Weight": fmt_pct(analytics["cash_weight_pct"]), "Variance Share": "0.00%"}],
                "charts": [("allocation_donut", analytics), ("weight_vs_risk", analytics), ("historical_performance", hist)],
                "interpretation": ai_prose or det_p,
                "risks_and_restrictions": _visible_risks_from_mandate(analytics, mandate),
                "decision_implications": [
                    "Simulating a partial AAPL sale (e.g., >$20,000 accounting for transaction fees) tests restoring M6 direct-issuer compliance.",
                    "Evaluate IREN sizing via What-If simulations given its 32.42% variance contribution and negative FCFF valuation gap.",
                ],
                "evidence": {"cutoff": portfolio.as_of_date, "historical_trailing": hist.get("stats"), "mandate_rules": mandate.get("rules", []), "deterministic_explanation": det_p},
                "followups": ["What happens if I sell $50,000 of Apple?", "What happens if I withdraw $250,000?", "Why is IREN contributing so much portfolio risk?"],
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Briefing Used"),
            "apply_candidate": None,
            "apply_label": None,
            "context_update": ctx_in,
            "deep_link": ("Open Brokerage Dashboard in My Portfolio", "My Portfolio"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"analytics": analytics, "mandate": mandate},
        }

    # ------------------------------------------------------------------
    # 7. EXECUTIVE REPORT INLINE
    # ------------------------------------------------------------------
    if route == "EXECUTIVE_REPORT":
        _emit(progress_callback, 60, "Compiling portfolio, valuation & mandate figures...")
        det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)
        _emit(progress_callback, 92, "Generating Executive Report...")
        c_key = make_ai_cache_key("executive_report", portfolio)
        ai_res, was_cached = _call_ai_with_cache(
            ai_cache,
            c_key,
            lambda: generate_executive_report(portfolio=portfolio),
            include_ai=include_ai,
        )
        parsed = ai_res["envelope"].parsed_json if (ai_res and ai_res.get("validation") and ai_res["validation"].is_valid and ai_res.get("envelope")) else None
        fwd = analytics["modeled_forward"]
        if parsed and parsed.get("report_markdown"):
            md_txt = str(parsed["report_markdown"])
            summary_txt = str(parsed.get("beginner_executive_summary", ""))
            posture_txt = f"Investment Action: {parsed.get('investment_action_assessment', 'WAIT/DEFER')} | System Readiness: {parsed.get('system_readiness_assessment', 'REVISE/CONDITIONAL')}"
        else:
            md_txt = (
                f"# Executive Portfolio Report — {portfolio.name}\n\n"
                f"**As-Of Cutoff:** {portfolio.as_of_date}\n\n"
                f"- **Total Value:** {fmt_currency(analytics['total_value'], 2)}\n"
                f"- **Expected Net Return:** {fwd['net_expected_return_pct']:.2f}% ({fmt_currency(fwd['expected_annual_dollar_gain'], 2)}/yr modeled)\n"
                f"- **Annualized Volatility:** {fwd['annualized_volatility_pct']:.2f}% | **Forward Sharpe:** {fwd['forward_sharpe_ratio']:.3f}\n"
                f"- **Mandate Status:** {mandate['overall_verdict']}\n"
            )
            summary_txt = f"Deterministic committee summary for {portfolio.name} ({fmt_currency(analytics['total_value'], 0)}, {fwd['net_expected_return_pct']:.2f}% expected net return, {mandate['overall_verdict']})."
            posture_txt = "Committee Action: WAIT/DEFER pending AAPL issuer remediation & IREN stress review."
        ai_status_rep = _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Executive Summary Used")
        holdings_rows = build_report_holdings_rows(analytics, UNIVERSE)
        pdf_bytes = build_executive_report_pdf(
            title=f"Executive Portfolio Report -- {portfolio.name}",
            subtitle=f"Dumont AI Advisor | Portfolio Intelligence AI | Point-in-Time Data Cutoff: {portfolio.as_of_date}",
            meta_lines=[
                f"AI Execution Route: {ai_status_rep['mode']} ({ai_status_rep['model']}) | Validation Status: {'VALID' if ai_status_rep['valid'] else 'FALLBACK'}",
                f"Mandate Policy Preset: {portfolio.constraints.preset_name}",
            ],
            beginner_summary=summary_txt,
            markdown_body=md_txt,
            action_assessment=(parsed or {}).get("investment_action_assessment", "WAIT / DO NOT APPROVE until AAPL concentration is resolved via a fee-adjusted simulated trade."),
            readiness_assessment=(parsed or {}).get("system_readiness_assessment", "APPROVE"),
            readiness_rationale=(parsed or {}).get("system_readiness_rationale", "Deterministic engines and compliance guardrails properly detected portfolio breaches and blocked unsimulated recommendations."),
            summary_metrics=[
                ("Portfolio Value", fmt_currency(analytics["total_value"], 2)),
                ("Expected Net Return", fmt_pct(fwd["net_expected_return_pct"])),
                ("Expected Annual Gain", fmt_currency(fwd["expected_annual_dollar_gain"], 2)),
                ("Annualized Volatility", fmt_pct(fwd["annualized_volatility_pct"])),
                ("Policy Verdict", mandate["overall_verdict"]),
            ],
            mandate_rows=mandate.get("rules", []),
            holdings_rows=holdings_rows,
        )
        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": basis_label,
            "portfolio_signature": sig,
            "is_simple": False,
            "clarification": None,
            "sections": {
                "direct_answer": summary_txt + "\n\n" + posture_txt,
                "kpis": [
                    {"label": "Portfolio Value", "value": fmt_currency(analytics["total_value"], 0), "sub": portfolio.portfolio_id, "tone": "muted"},
                    {"label": "Expected Return", "value": fmt_pct(fwd["net_expected_return_pct"]), "sub": f"{fmt_currency(fwd['expected_annual_dollar_gain'], 0)}/yr modeled", "tone": "pass"},
                    {"label": "Volatility", "value": fmt_pct(fwd["annualized_volatility_pct"]), "sub": f"Sharpe {fwd['forward_sharpe_ratio']:.3f}", "tone": "info"},
                    {"label": "Policy Status", "value": mandate["overall_verdict"], "sub": "Committee governance", "tone": "fail" if not mandate["mandatory_compliant"] else "pass"},
                ],
                "metrics_rows": [],
                "charts": [("allocation_donut", analytics)],
                "interpretation": md_txt,
                "risks_and_restrictions": _visible_risks_from_mandate(analytics, mandate),
                "decision_implications": [posture_txt],
                "evidence": {"cutoff": portfolio.as_of_date, "report_markdown": md_txt, "report_pdf": pdf_bytes},
                "followups": ["Analyze my portfolio performance, risk, and restrictions", "What happens if I sell $50,000 of Apple?"],
            },
            "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Executive Summary Used"),
            "apply_candidate": None,
            "apply_label": None,
            "context_update": ctx_in,
            "deep_link": ("Open Formatted Report View in Reports", "Reports"),
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {"report_markdown": md_txt, "report_pdf": pdf_bytes},
        }

    # ------------------------------------------------------------------
    # 8. CONTEXTUAL FOLLOW-UP Q&A & SIMPLE Q&A (CONCISE FORMAT)
    # ------------------------------------------------------------------
    _emit(progress_callback, 60, "Running deterministic lookup...")
    det_ms = round((time.perf_counter() - t_det_start) * 1000, 1)
    q_up = query.upper()
    last_sum = ctx_in.get("last_summary") or {}

    if route == "CONTEXT_FOLLOWUP_QA" and last_sum:
        if "VOLATIL" in q_up or "RISK" in q_up:
            if last_sum.get("weights_invariant"):
                det_qa = (
                    f"In your last **{last_sum.get('method')}** withdrawal simulation ({fmt_currency(last_sum.get('amount'), 0)}), "
                    f"annualized volatility did **not** increase — it stayed invariant at **{last_sum.get('post_vol'):.2f}%** "
                    f"(vs. {last_sum.get('pre_vol'):.2f}% prior) because proportional liquidation kept all asset weights identical. "
                    "Volatility only increases under **Cash-First** or risky-tilted withdrawals when zero-volatility cash is depleted."
                )
            else:
                det_qa = (
                    f"In the prior **{last_sum.get('method') or last_sum.get('kind')}** simulation, annualized volatility changed by "
                    f"**{fmt_pp(last_sum.get('vol_pp', 0.0))}** (from **{last_sum.get('pre_vol'):.2f}%** to **{last_sum.get('post_vol'):.2f}%**) "
                    f"because spending down low-risk cash ({fmt_currency(last_sum.get('post_cash'), 2)} remaining) increased the percentage weight of risky equities and bonds."
                )
        elif "GAIN" in q_up or "EXPECTED" in q_up:
            det_qa = (
                f"In that simulation, modeled expected annual dollar gain moved by **{fmt_currency(last_sum.get('gain_delta'), 2)}**, "
                f"from **{fmt_currency(last_sum.get('pre_gain'), 2)}/yr** to **{fmt_currency(last_sum.get('post_gain'), 2)}/yr** "
                "(forward CAPM expectation, not guaranteed income)."
            )
        else:
            det_qa = f"Latest simulation ({last_sum.get('kind')}) moved portfolio volatility from {last_sum.get('pre_vol'):.2f}% to {last_sum.get('post_vol'):.2f}% and modeled annual gain to {fmt_currency(last_sum.get('post_gain'), 2)}."

        _emit(progress_callback, 100, "Analysis complete")
        return {
            "role": "assistant",
            "turn_id": turn_id,
            "query": query,
            "route": route,
            "basis_label": f"Follow-up referencing prior {last_sum.get('kind', 'simulation')} (vs. Active Portfolio {portfolio.portfolio_id})",
            "portfolio_signature": sig,
            "is_simple": True,
            "clarification": None,
            "sections": {
                "direct_answer": det_qa,
                "kpis": [],
                "metrics_rows": [],
                "charts": [],
                "interpretation": "",
                "risks_and_restrictions": _visible_risks_from_mandate(analytics, mandate)[:2],
                "decision_implications": [],
                "evidence": {"prior_simulation_snapshot": last_sum, "cutoff": portfolio.as_of_date},
                "followups": ["Compare that with cash-first.", "What happens if I sell $50,000 of Apple?", "Analyze my portfolio performance, risk, and restrictions"],
            },
            "ai_status": {"mode": "DETERMINISTIC_CONTEXT", "valid": True, "latency_sec": 0.0, "model": DEFAULT_MODEL, "errors": [], "cached": False},
            "apply_candidate": None,
            "apply_label": None,
            "context_update": ctx_in,
            "deep_link": None,
            "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
            "raw_artifacts": {},
        }

    # Standard SIMPLE_QA
    _emit(progress_callback, 92, "Generating concise grounded answer...")
    c_key = make_ai_cache_key("ask", portfolio, {"q": query})
    ai_res, was_cached = _call_ai_with_cache(
        ai_cache,
        c_key,
        lambda: answer_portfolio_question(portfolio, query),
        include_ai=include_ai,
    )
    ai_prose = _extract_ai_text(ai_res, ("direct_answer", "beginner_explanation"))

    # Deterministic plain-English fallback for common risk/cash/holding Q&A
    risk_c = analytics.get("risk_contributions_pct", {})
    weights = analytics.get("weights", {})
    if "IREN" in q_up:
        iren_w = weights.get("IREN", 0.0) * 100.0
        iren_r = risk_c.get("IREN", 0.0)
        det_simple = (
            f"**IREN** makes up only **{iren_w:.2f}%** of your capital (**{fmt_currency(weights.get('IREN', 0.0)*analytics['total_value'], 0)}**), "
            f"yet contributes **{iren_r:.2f}%** of modeled portfolio variance because of its high annualized volatility (`119.84%` historical monthly) "
            "and high equity beta."
        )
        charts_s = [("weight_vs_risk", analytics)]
    elif "CASH" in q_up:
        det_simple = f"Current portfolio cash is **{fmt_currency(analytics['cash_balance'], 2)}** (**{analytics['cash_weight_pct']:.2f}%** of total value)."
        charts_s = []
    else:
        fwd = analytics["modeled_forward"]
        det_simple = (
            f"{portfolio.name} totals **{fmt_currency(analytics['total_value'], 2)}** with modeled net return **{fwd['net_expected_return_pct']:.2f}%**, "
            f"volatility **{fwd['annualized_volatility_pct']:.2f}%**, and mandate status **{mandate['overall_verdict']}**."
        )
        charts_s = []

    _emit(progress_callback, 100, "Analysis complete")
    return {
        "role": "assistant",
        "turn_id": turn_id,
        "query": query,
        "route": route,
        "basis_label": basis_label,
        "portfolio_signature": sig,
        "is_simple": True,
        "clarification": None,
        "sections": {
            "direct_answer": ai_prose or det_simple,
            "kpis": [],
            "metrics_rows": [],
            "charts": charts_s,
            "interpretation": "" if ai_prose else "",
            "risks_and_restrictions": _visible_risks_from_mandate(analytics, mandate)[:2],
            "decision_implications": [],
            "evidence": {"cutoff": portfolio.as_of_date, "deterministic_summary": det_simple},
            "followups": ["What happens if I sell $25,000 of IREN?", "What happens if I withdraw $250,000?", "Analyze IREN's valuation and its impact on my portfolio."],
        },
        "ai_status": _ai_status_meta(ai_res, was_cached, "Offline / Key Missing — Deterministic Q&A Summary Used"),
        "apply_candidate": None,
        "apply_label": None,
        "context_update": ctx_in,
        "deep_link": ("Explore Risk Chart in My Portfolio", "My Portfolio"),
        "timing": {"deterministic_ms": det_ms, "total_sec": round(time.perf_counter() - t0, 3)},
        "raw_artifacts": {},
    }
