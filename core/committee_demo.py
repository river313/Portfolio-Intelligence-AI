"""
core/committee_demo.py — Reproducible Committee Demonstration Case (Phase 2B)

Constructs a diversified starting portfolio ($1.0M) and simulates a proposed
transaction into a DCF-supported equity (IREN) with configurable constraints
and corporate-to-portfolio Bear stress, without predetermining the final recommendation.
"""

from __future__ import annotations

from typing import Any, Dict

from core.corporate_dcf import value_company
from core.models import MandateConstraints, ScenarioDefinition
from core.portfolio_engine import build_portfolio_from_target_weights
from core.scenario_bridge import compare_pre_post_trade_stress
from core.sec_fundamentals import (
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.trade_simulator import simulate_trade
from core.universe import COMMON_AS_OF_DATE


def run_committee_demonstration() -> Dict[str, Any]:
    """Execute the Phase 2B integrated corporate-to-portfolio demonstration case."""
    constraints = MandateConstraints(
        preset_name="Capstone Committee Demo Mandate",
        horizon_years=5,
        benchmark_ticker="SPY",
        target_net_return_pct=7.00,
        min_cash_pct=2.00,
        min_reserve_pct=20.00,
        min_liquidity_pct=90.00,
        liquidity_window_days=5,
        max_single_issuer_pct=8.00,
        max_sector_pct=60.00,
        max_equity_pct=70.00,
        max_volatility_pct=13.00,
        max_turnover_pct=25.00,
        downside_alert_pct=6.00,
        advisory_fee_bps=10.0,
        transaction_cost_bps=10.0,
    )

    starting_portfolio = build_portfolio_from_target_weights(
        portfolio_id="committee_demo_v1",
        name="Capstone Committee Demonstration Portfolio ($1.0M)",
        total_capital_usd=1_000_000.0,
        target_weights={"CASH": 0.05, "SPY": 0.35, "QQQ": 0.15, "IEF": 0.25, "LQD": 0.15, "AAPL": 0.05},
        constraints=constraints,
        as_of_date=COMMON_AS_OF_DATE,
    )

    iren_val = value_company("IREN", as_of_date=COMMON_AS_OF_DATE)
    aapl_val = value_company("AAPL", as_of_date=COMMON_AS_OF_DATE)
    jpm_val = value_company("JPM", as_of_date=COMMON_AS_OF_DATE)

    # Proposed Trade: Allocate $60,000 (6.0%) into IREN funded by reducing SPY
    trade_impact = simulate_trade(
        portfolio=starting_portfolio,
        action="BUY",
        ticker="IREN",
        amount=60_000.0,
        amount_mode="dollars",
        funding_source="SELL_HOLDING",
        funding_ticker="SPY",
    )

    # Corporate-to-Portfolio Stress: IREN Bear Scenario
    bear_scenario = ScenarioDefinition(
        scenario_id="iren_bear_stress",
        label="IREN Bear Operating Stress (Cash Gross Margin 65%, Rev Growth -5pp/yr, CapEx 1.05x)",
        target_ticker="IREN",
        gross_margin_override=0.65,
        revenue_growth_shift_pp=-0.05,
        capex_multiplier=1.05,
    )
    bridge_comparison = compare_pre_post_trade_stress(
        trade_impact.pre_portfolio,
        trade_impact.post_portfolio,
        bear_scenario,
        as_of_date=COMMON_AS_OF_DATE,
    )

    # Re-evaluate post-trade mandate including integrated scenario loss
    post_scen_loss = bridge_comparison["post_stress"]["portfolio_pct_impact"]
    from core.mandate_engine import evaluate_mandate
    integrated_post_mandate = evaluate_mandate(
        trade_impact.post_portfolio,
        trade_impact.post_analytics,
        scenario_loss_pct=post_scen_loss,
        turnover_pct=trade_impact.turnover_pct,
    )

    iren_sec = extract_company_financials("IREN", market_price=iren_val.market_price)
    iren_screens = {
        "buffett": evaluate_buffett_checks(iren_sec.rows),
        "graham": evaluate_graham_checks(iren_sec.rows),
        "burry": evaluate_burry_checks(iren_sec.rows),
    }

    return {
        "as_of_date": COMMON_AS_OF_DATE,
        "valuations": {"IREN": iren_val, "AAPL": aapl_val, "JPM": jpm_val},
        "iren_sec_screens": iren_screens,
        "trade_impact": trade_impact,
        "bridge_comparison": bridge_comparison,
        "integrated_post_mandate": integrated_post_mandate,
    }
