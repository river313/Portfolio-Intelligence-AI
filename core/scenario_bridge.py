"""
core/scenario_bridge.py — Integrated Corporate-to-Portfolio Scenario Transmission

Transmission Mechanism:
  Corporate Operating Assumptions -> 3-Statement Cash Flow -> Stressed FCFF Intrinsic Value
  -> Limited-Liability Stock Valuation-Convergence Stress -> Portfolio Dollar & % Loss
  -> Integrated Mandate & Committee Decision Eligibility

Strict Methodological Guardrails:
  1. Long-only equity limited-liability floor: a negative residual equity DCF value is
     recorded separately from the stock price floor ($0.00), bounding equity loss at -100%.
  2. Never treats valuation-convergence stress as a return forecast, probability of loss,
     or historical maximum drawdown.
  3. Propagates corporate validation failures (unsupported DCF like JPM, broken BS,
     min-cash breach, WACC <= g, negative terminal FCFF) as explicit 'UNAVAILABLE' into
     portfolio scenario loss and mandate eligibility — never converts failures to 0% risk.
  4. Optional interest-rate shocks (dgs10_shift_bps) distinguish prospective bond yield
     changes from immediate duration-approximated bond price impact (-D_eff * delta_y).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.corporate_dcf import (
    COMPANY_PROFILES,
    calculate_fcff_dcf,
    check_dcf_eligibility,
    run_company_proforma,
)
from core.mandate_engine import evaluate_mandate
from core.market_data import get_actual_unadjusted_prices
from core.models import Portfolio, ScenarioDefinition
from core.portfolio_engine import analyze_portfolio
from core.universe import COMMON_AS_OF_DATE, UNIVERSE


def run_corporate_to_portfolio_stress(
    portfolio: Portfolio,
    scenario: ScenarioDefinition,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Dict[str, Any]:
    """
    Execute an integrated corporate-to-portfolio stress test on a Portfolio.
    """
    if not scenario.target_ticker:
        raise ValueError("ScenarioDefinition requires target_ticker for corporate-to-portfolio bridge.")

    t_up = scenario.target_ticker.strip().upper()
    analytics = analyze_portfolio(portfolio)
    pre_total = analytics["total_value"]
    weights = analytics["weights"]
    held_weight = weights.get(t_up, 0.0)
    held_dollars = held_weight * pre_total

    # 1. Check corporate DCF eligibility & run corporate engine
    refusal = check_dcf_eligibility(t_up)
    if refusal:
        mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=None)
        return {
            "scenario_id": scenario.scenario_id,
            "label": scenario.label,
            "as_of_date": as_of_date,
            "target_ticker": t_up,
            "corporate_validation_passed": False,
            "corporate_error": refusal,
            "portfolio_scenario_status": "UNAVAILABLE",
            "held_weight_pct": round(held_weight * 100.0, 2),
            "held_dollars": round(held_dollars, 2),
            "portfolio_dollar_impact": None,
            "portfolio_pct_impact": None,
            "mandate_evaluation": mandate,
            "methodology_note": (
                "Corporate valuation failed eligibility or validation; portfolio scenario risk "
                "cannot be computed and is propagated as UNAVAILABLE (never zero risk)."
            ),
        }

    prices = get_actual_unadjusted_prices(as_of_date)
    mkt_price = prices[t_up]
    profile = COMPANY_PROFILES[t_up]
    base_wacc = profile["base_assumptions"]["wacc"]
    shocked_wacc = base_wacc + (scenario.dgs10_shift_bps / 10000.0)

    overrides: Dict[str, Any] = {}
    if scenario.gross_margin_override is not None:
        overrides["gross_margin"] = scenario.gross_margin_override
    if scenario.revenue_growth_shift_pp != 0.0:
        overrides["revenue_growth_shift"] = scenario.revenue_growth_shift_pp
    if scenario.capex_multiplier != 1.0:
        overrides["capex_multiplier"] = scenario.capex_multiplier

    try:
        base_pf = run_company_proforma(t_up)
        base_dcf = calculate_fcff_dcf(base_pf, wacc=base_wacc, use_unlevered_tax=True)
        shock_pf = run_company_proforma(t_up, custom_assumptions=overrides)
        shock_dcf = calculate_fcff_dcf(shock_pf, wacc=shocked_wacc, use_unlevered_tax=True)
    except ValueError as err:
        mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=None)
        return {
            "scenario_id": scenario.scenario_id,
            "label": scenario.label,
            "as_of_date": as_of_date,
            "target_ticker": t_up,
            "corporate_validation_passed": False,
            "corporate_error": str(err),
            "portfolio_scenario_status": "UNAVAILABLE",
            "held_weight_pct": round(held_weight * 100.0, 2),
            "held_dollars": round(held_dollars, 2),
            "portfolio_dollar_impact": None,
            "portfolio_pct_impact": None,
            "mandate_evaluation": mandate,
            "methodology_note": (
                "Corporate pro-forma or DCF validation failed under scenario parameters; "
                "propagated as UNAVAILABLE to portfolio and committee checks."
            ),
        }

    base_vps = base_dcf["value_per_share"]
    shock_vps_raw = shock_dcf["value_per_share"]
    # Limited-liability floor for long-only common stock
    shock_price_floor = max(0.0, shock_vps_raw)
    base_price_floor = max(0.0, base_vps)

    # Stock-level valuation-convergence shock from actual market price to stressed intrinsic value
    stock_conv_shock = (shock_price_floor - mkt_price) / mkt_price
    stock_conv_shock = max(-1.0, stock_conv_shock)  # strict -100% bound
    rel_dcf_change_pct = ((shock_price_floor - base_price_floor) / base_price_floor * 100.0) if base_price_floor > 0 else None

    # 2. Compute portfolio dollar & percentage impact
    # Non-target equity/fund holdings are held at 0% shock unless explicit macro/rate shock supplied
    dy = scenario.dgs10_shift_bps / 10000.0
    position_impacts: List[Dict[str, Any]] = []
    total_dollar_impact = 0.0

    if portfolio.cash_balance > 0:
        position_impacts.append({
            "ticker": "CASH",
            "pre_value": round(portfolio.cash_balance, 2),
            "shock_pct": 0.0,
            "dollar_impact": 0.0,
            "assumption": "Cash principal unchanged (0.0% price duration).",
        })

    for h in portfolio.holdings:
        tk = h.ticker.upper()
        meta = UNIVERSE[tk]
        if tk == t_up:
            pos_shock = stock_conv_shock
            note = (
                f"Valuation-convergence stress from actual price ${mkt_price:.2f} to stressed "
                f"DCF value ${shock_price_floor:.2f} (raw model residual: ${shock_vps_raw:.2f})."
            )
        elif meta.approx_effective_duration is not None and dy != 0.0:
            # Immediate bond price effect via duration (-D_eff * delta_y); distinct from prospective yield!
            pos_shock = max(-1.0, -meta.approx_effective_duration * dy)
            note = (
                f"Immediate duration price impact (-{meta.approx_effective_duration:.2f} yr * "
                f"{scenario.dgs10_shift_bps:+.0f} bps); prospective yield changes separately by {scenario.dgs10_shift_bps:+.0f} bps."
            )
        elif meta.asset_class == "equity" and scenario.equity_market_shock_pct != 0.0:
            pos_shock = max(-1.0, scenario.equity_market_shock_pct)
            note = f"User-specified broad equity shock ({scenario.equity_market_shock_pct*100:+.2f}%)."
        else:
            pos_shock = 0.0
            note = "Held constant (0.0% shock) to isolate target corporate transmission."

        d_imp = h.market_value * pos_shock
        total_dollar_impact += d_imp
        position_impacts.append({
            "ticker": tk,
            "pre_value": round(h.market_value, 2),
            "shock_pct": round(pos_shock * 100.0, 2),
            "dollar_impact": round(d_imp, 2),
            "assumption": note,
        })

    port_pct_impact = (total_dollar_impact / pre_total) * 100.0
    post_stress_val = pre_total + total_dollar_impact
    mandate = evaluate_mandate(portfolio, analytics, scenario_loss_pct=port_pct_impact)

    return {
        "scenario_id": scenario.scenario_id,
        "label": scenario.label,
        "as_of_date": as_of_date,
        "target_ticker": t_up,
        "corporate_validation_passed": True,
        "portfolio_scenario_status": "COMPUTED",
        "actual_market_price": round(mkt_price, 2),
        "corporate_base_dcf_vps": base_vps,
        "corporate_shocked_dcf_vps_raw": shock_vps_raw,
        "corporate_shocked_price_floor": round(shock_price_floor, 2),
        "relative_dcf_change_pct": round(rel_dcf_change_pct, 2) if rel_dcf_change_pct is not None else None,
        "stock_valuation_convergence_shock_pct": round(stock_conv_shock * 100.0, 2),
        "dgs10_shift_bps": scenario.dgs10_shift_bps,
        "held_weight_pct": round(held_weight * 100.0, 2),
        "held_dollars": round(held_dollars, 2),
        "portfolio_pre_value": round(pre_total, 2),
        "portfolio_post_stress_value": round(post_stress_val, 2),
        "portfolio_dollar_impact": round(total_dollar_impact, 2),
        "portfolio_pct_impact": round(port_pct_impact, 2),
        "position_impacts": position_impacts,
        "mandate_evaluation": mandate,
        "other_holdings_assumption": (
            "Non-target holdings remain at 0.0% shock unless dgs10_shift_bps (duration impact on bonds) "
            "or equity_market_shock_pct is explicitly specified."
        ),
        "methodology_note": (
            "Valuation-convergence stress (not a return forecast, probability of loss, or historical max drawdown). "
            "Long-only common equity losses are floored at -100% under limited liability."
        ),
    }


def compare_pre_post_trade_stress(
    pre_portfolio: Portfolio,
    post_portfolio: Portfolio,
    scenario: ScenarioDefinition,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Dict[str, Any]:
    """Run identical corporate-to-portfolio stress before and after a proposed trade."""
    pre_res = run_corporate_to_portfolio_stress(pre_portfolio, scenario, as_of_date=as_of_date)
    post_res = run_corporate_to_portfolio_stress(post_portfolio, scenario, as_of_date=as_of_date)
    delta_dollars = (
        round(post_res["portfolio_dollar_impact"] - pre_res["portfolio_dollar_impact"], 2)
        if (pre_res["corporate_validation_passed"] and post_res["corporate_validation_passed"])
        else None
    )
    delta_pct = (
        round(post_res["portfolio_pct_impact"] - pre_res["portfolio_pct_impact"], 2)
        if (pre_res["corporate_validation_passed"] and post_res["corporate_validation_passed"])
        else None
    )
    return {
        "scenario_id": scenario.scenario_id,
        "pre_stress": pre_res,
        "post_stress": post_res,
        "incremental_stress_dollar_impact": delta_dollars,
        "incremental_stress_pct_impact": delta_pct,
    }
