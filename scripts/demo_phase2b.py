"""
scripts/demo_phase2b.py — Minimal CLI Demonstration Harness for Phase 2B Engines

Prints verified corporate valuations, SEC screening summaries, demonstration
portfolio analytics, before/after trade simulation, and corporate-to-portfolio
Bear stress results without launching the full Streamlit UI or GenAI calls.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.committee_demo import run_committee_demonstration


def main() -> None:
    res = run_committee_demonstration()
    print("=" * 88)
    print("PORTFOLIO INTELLIGENCE AI — PHASE 2B DETERMINISTIC ENGINE DEMONSTRATION")
    print(f"Common Analysis Cutoff: {res['as_of_date']}")
    print("=" * 88)

    print("\n1. CORPORATE VALUATION SUMMARY:")
    for tk, v in res["valuations"].items():
        if v.dcf_supported:
            print(
                f"  {tk:<5} | Actual Px=${v.market_price:,.2f} | Base=${v.fcff_base_per_share:,.2f} "
                f"(Bear=${v.fcff_bear_per_share:,.2f}, Bull=${v.fcff_bull_per_share:,.2f}) | "
                f"EV=${v.enterprise_value_m:,.2f}M | Eq=${v.equity_value_m:,.2f}M | "
                f"Gap=${v.max_bs_gap_m:.4f}M | Implied Gap={v.dcf_upside_downside_pct:+.2f}%"
            )
        else:
            print(f"  {tk:<5} | Actual Px=${v.market_price:,.2f} | REFUSED/UNAVAILABLE: {v.refusal_reason}")

    imp = res["trade_impact"]
    print(f"\n2. TRADE SIMULATOR ({imp.action} ${imp.executed_dollars:,.2f} {imp.ticker} @ ${imp.execution_unadjusted_price:.2f}, funded via {imp.funding_source} {imp.funding_ticker}):")
    print(f"  Executed Shares: {imp.executed_shares:,.4f} | Tx Cost: ${imp.transaction_cost_usd:,.2f} | Recon OK: {imp.reconciliation_ok}")
    print(f"  Pre  Value=${imp.pre_analytics['total_value']:,.2f} | Modeled Net={imp.pre_analytics['modeled_forward']['net_expected_return_pct']:.2f}% | Vol={imp.pre_analytics['modeled_forward']['annualized_volatility_pct']:.2f}% | Sharpe={imp.pre_analytics['modeled_forward']['forward_sharpe_ratio']}")
    print(f"  Post Value=${imp.post_analytics['total_value']:,.2f} | Modeled Net={imp.post_analytics['modeled_forward']['net_expected_return_pct']:.2f}% | Vol={imp.post_analytics['modeled_forward']['annualized_volatility_pct']:.2f}% | Sharpe={imp.post_analytics['modeled_forward']['forward_sharpe_ratio']}")
    print(f"  Historical Trailing (Pre): Return={imp.pre_analytics['historical_trailing']['historical_ann_arith_return_pct']:.2f}%, CAGR={imp.pre_analytics['historical_trailing']['historical_cagr_pct']}%, MaxDD={imp.pre_analytics['historical_trailing']['historical_max_drawdown_pct']}%")

    br = res["bridge_comparison"]
    print(f"\n3. CORPORATE-TO-PORTFOLIO BEAR STRESS ({br['scenario_id']}):")
    print(f"  Pre-Trade  Impact: ${br['pre_stress']['portfolio_dollar_impact']:,.2f} ({br['pre_stress']['portfolio_pct_impact']:+.2f}%)")
    print(f"  Post-Trade Impact: ${br['post_stress']['portfolio_dollar_impact']:,.2f} ({br['post_stress']['portfolio_pct_impact']:+.2f}%) | Stock Shock={br['post_stress']['stock_valuation_convergence_shock_pct']:+.2f}%")
    print(f"  Post-Trade Integrated Mandate Verdict: {res['integrated_post_mandate']['overall_verdict']}")
    print(f"    Mandatory Fails: {res['integrated_post_mandate']['mandatory_failures']}")
    print(f"    Objective Fails: {res['integrated_post_mandate']['objective_failures']}")
    print(f"    Unavailable:     {res['integrated_post_mandate']['unavailable_checks']}")
    print("=" * 88)


if __name__ == "__main__":
    main()
