"""
tests/test_core_engines.py — Portfolio, Mandate, Trade Simulator, SEC & Cross-Component Tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.committee_demo import run_committee_demonstration
from core.mandate_engine import evaluate_mandate
from core.market_data import get_actual_unadjusted_prices
from core.models import MandateConstraints, ScenarioDefinition
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_quantities,
    build_portfolio_from_target_weights,
    compute_capm_expected_returns,
)
from core.scenario_bridge import run_corporate_to_portfolio_stress
from core.sec_fundamentals import (
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.trade_simulator import simulate_trade


class TestCoreEnginesAndIntegration(unittest.TestCase):
    def test_sec_fundamentals_all_six_equities_and_bank_guards(self) -> None:
        prices = get_actual_unadjusted_prices()

        cost = extract_company_financials("COST", market_price=prices["COST"])
        self.assertEqual(len(cost.rows), 5)
        self.assertEqual(evaluate_buffett_checks(cost.rows)["passed_count"], 3)
        self.assertEqual(evaluate_graham_checks(cost.rows, 2.0)["check1"]["status"], "FAIL")
        self.assertEqual(evaluate_graham_checks(cost.rows, 1.0)["check1"]["status"], "PASS")
        self.assertEqual(evaluate_burry_checks(cost.rows)["passed_count"], 2)

        # NVDA tag-transition check must yield 5 fiscal years through 2026-01-25
        nvda = extract_company_financials("NVDA", market_price=prices["NVDA"])
        self.assertEqual(len(nvda.rows), 5)
        self.assertEqual(nvda.latest_fiscal_year_end, "2026-01-25")

        # JPM commercial bank ratios must NOT be misapplied
        jpm = extract_company_financials("JPM", market_price=prices["JPM"])
        jpm_last = jpm.rows[-1]
        self.assertEqual(jpm_last["operating_margin"], "not applicable (commercial bank)")
        self.assertEqual(jpm_last["roic"], "not applicable (commercial bank)")
        self.assertEqual(jpm_last["free_cash_flow"], "not applicable (commercial bank)")
        self.assertEqual(jpm_last["current_ratio"], "not applicable (commercial bank)")
        self.assertEqual(evaluate_buffett_checks(jpm.rows)["check2"]["status"], "NOT KNOWN")

    def test_portfolio_analytics_and_capm_separation(self) -> None:
        p = build_portfolio_from_target_weights(
            "p1", "Test Balanced", 100_000.0,
            {"CASH": 0.10, "SPY": 0.60, "IEF": 0.30},
            MandateConstraints(benchmark_ticker="SPY", advisory_fee_bps=10.0),
        )
        an = analyze_portfolio(p)
        self.assertAlmostEqual(an["total_value"], 100_000.0, places=2)
        self.assertAlmostEqual(an["cash_weight_pct"], 10.0, places=2)
        self.assertAlmostEqual(sum(an["weights"].values()), 1.0, places=6)

        # Verify expected return arithmetic matches CAPM + Yield minus fee drag
        capm = compute_capm_expected_returns("SPY")
        expected_gross = (
            0.10 * capm["expected_gross_returns"]["CASH"]
            + 0.60 * capm["expected_gross_returns"]["SPY"]
            + 0.30 * capm["expected_gross_returns"]["IEF"]
        )
        self.assertAlmostEqual(an["modeled_forward"]["gross_expected_return_pct"], round(expected_gross * 100.0, 2), places=2)
        self.assertNotEqual(
            an["modeled_forward"]["net_expected_return_pct"],
            an["historical_trailing"]["historical_ann_arith_return_pct"],
        )

    def test_trade_simulator_actions_and_refusals(self) -> None:
        prices = get_actual_unadjusted_prices()
        base = build_portfolio_from_quantities(
            "sim_test", "Sim Portfolio",
            cash_balance=20_000.0,
            quantities={"SPY": 100.0, "IEF": 200.0},
            constraints=MandateConstraints(transaction_cost_bps=10.0, max_single_issuer_pct=8.0),
        )
        pre_total = base.total_value

        # 1. Buy new stock from CASH
        t1 = simulate_trade(base, "BUY", "AAPL", amount=10_000.0, amount_mode="dollars", funding_source="CASH")
        self.assertTrue(t1.reconciliation_ok)
        self.assertAlmostEqual(t1.transaction_cost_usd, 10.0, places=2)
        self.assertAlmostEqual(t1.post_analytics["total_value"], pre_total - 10.0, places=2)

        # 2. New Capital Contribution separates contribution from investment gain
        t2 = simulate_trade(base, "BUY", "AAPL", amount=15_000.0, amount_mode="dollars", funding_source="NEW_CONTRIBUTION")
        self.assertTrue(t2.reconciliation_ok)
        self.assertAlmostEqual(t2.new_capital_contribution_usd, 15_015.0, places=2)
        self.assertAlmostEqual(t2.deltas["investment_value_ex_contrib_usd"], -15.0, places=2)

        # 3. Sell entire holding
        t3 = simulate_trade(base, "SELL", "IEF")
        self.assertTrue(t3.reconciliation_ok)
        self.assertEqual(len(t3.post_analytics["positions"]), 1)

        # 4. Rebalance
        t4 = simulate_trade(base, "REBALANCE", "REBALANCE", target_weights={"CASH": 0.10, "SPY": 0.50, "IEF": 0.40})
        self.assertTrue(t4.reconciliation_ok)
        self.assertAlmostEqual(t4.post_analytics["cash_weight_pct"], 10.0, places=1)

        # 5. Overselling refusal
        with self.assertRaises(ValueError):
            simulate_trade(base, "SELL", "SPY", amount=9999.0, amount_mode="shares")

        # 6. Insufficient cash refusal
        with self.assertRaises(ValueError):
            simulate_trade(base, "BUY", "AAPL", amount=50_000.0, amount_mode="dollars", funding_source="CASH")

        # 7. Concentration limit breach (> 8% direct stock)
        t_conc = simulate_trade(base, "BUY", "AAPL", amount=19_000.0, amount_mode="dollars", funding_source="CASH")
        self.assertFalse(t_conc.post_mandate["mandatory_compliant"])
        self.assertIn("Direct Single-Issuer / Single-Stock Ceiling", t_conc.post_mandate["mandatory_failures"])

    def test_lookthrough_unavailable_vs_direct_only_mandate(self) -> None:
        # Portfolio with ETF -> lookthrough must be UNAVAILABLE (never silently PASS)
        p_etf = build_portfolio_from_target_weights("etf", "With ETF", 100_000.0, {"SPY": 0.80, "BIL": 0.20})
        m_etf = evaluate_mandate(p_etf, analyze_portfolio(p_etf))
        lt_rule = [r for r in m_etf["rules"] if r["rule_id"] == "M7_LOOKTHROUGH_ISSUER"][0]
        self.assertEqual(lt_rule["status"], "UNAVAILABLE")

        # Portfolio with direct stock + cash only -> lookthrough is PASS
        p_dir = build_portfolio_from_target_weights("dir", "Direct Only", 100_000.0, {"CASH": 0.95, "AAPL": 0.05})
        m_dir = evaluate_mandate(p_dir, analyze_portfolio(p_dir))
        lt_dir = [r for r in m_dir["rules"] if r["rule_id"] == "M7_LOOKTHROUGH_ISSUER"][0]
        self.assertEqual(lt_dir["status"], "PASS")

    def test_cross_component_contradictions_and_failure_propagation(self) -> None:
        # CROSS-COMPONENT FAILURE TEST 1:
        # Portfolio holds JPM; corporate DCF refuses JPM -> scenario_bridge must propagate
        # UNAVAILABLE into scenario loss & mandate evaluation (never 0% risk).
        p_jpm = build_portfolio_from_target_weights("jpm_p", "With JPM", 100_000.0, {"CASH": 0.50, "JPM": 0.50})
        scen_jpm = ScenarioDefinition(scenario_id="jpm_bad", label="JPM Test", target_ticker="JPM")
        res_jpm = run_corporate_to_portfolio_stress(p_jpm, scen_jpm)
        self.assertFalse(res_jpm["corporate_validation_passed"])
        self.assertEqual(res_jpm["portfolio_scenario_status"], "UNAVAILABLE")
        self.assertIsNone(res_jpm["portfolio_dollar_impact"])
        s9_rule = [r for r in res_jpm["mandate_evaluation"]["rules"] if r["rule_id"] == "O3_SCENARIO_LOSS"][0]
        self.assertEqual(s9_rule["status"], "UNAVAILABLE")

        # CROSS-COMPONENT FAILURE TEST 2:
        # IREN CapEx 1.15x Bear stress triggers min-cash refusal -> propagates UNAVAILABLE
        p_iren = build_portfolio_from_target_weights("iren_p", "With IREN", 100_000.0, {"CASH": 0.94, "IREN": 0.06})
        scen_fail = ScenarioDefinition(
            scenario_id="iren_liq_breach", label="IREN Liquidity Breach",
            target_ticker="IREN", gross_margin_override=0.65, revenue_growth_shift_pp=-0.05, capex_multiplier=1.15,
        )
        res_fail = run_corporate_to_portfolio_stress(p_iren, scen_fail)
        self.assertFalse(res_fail["corporate_validation_passed"])
        self.assertEqual(res_fail["portfolio_scenario_status"], "UNAVAILABLE")

        # CROSS-COMPONENT CONTRADICTION TEST 3 (Committee Demonstration Case):
        # Buying 6% IREN clears the 8% single-issuer cap and increases CAPM modeled return,
        # yet breaches the 13% volatility cap and creates negative Bear corporate-bridge loss.
        demo = run_committee_demonstration()
        imp = demo["trade_impact"]
        bridge = demo["bridge_comparison"]
        self.assertTrue(imp.reconciliation_ok)
        self.assertGreater(imp.deltas["net_expected_return_pp"], 0.0)
        self.assertGreater(imp.deltas["volatility_pp"], 4.0)
        self.assertIn("Maximum Portfolio Volatility", demo["integrated_post_mandate"]["objective_failures"])
        self.assertLess(bridge["post_stress"]["portfolio_dollar_impact"], -50_000.0)
        self.assertGreaterEqual(bridge["post_stress"]["stock_valuation_convergence_shock_pct"], -100.0)

    def test_rate_shock_distinguishes_bond_duration_price_loss(self) -> None:
        p_bond = build_portfolio_from_target_weights("bond_p", "Bond Heavy", 100_000.0, {"IEF": 0.50, "AAPL": 0.50})
        scen_rate = ScenarioDefinition(
            scenario_id="rate_up_100", label="+100 bps DGS10 Shock",
            target_ticker="AAPL", dgs10_shift_bps=100.0,
        )
        res = run_corporate_to_portfolio_stress(p_bond, scen_rate)
        self.assertTrue(res["corporate_validation_passed"])
        ief_pos = [x for x in res["position_impacts"] if x["ticker"] == "IEF"][0]
        # +100 bps rate increase causes immediate negative duration price impact (-7.3% on IEF)
        self.assertLess(ief_pos["dollar_impact"], -3000.0)

    def test_fresh_clone_without_gitignored_price_cache(self) -> None:
        from unittest.mock import patch
        nonexistent_cache = ROOT / "data" / "cache" / "_nonexistent_fresh_clone_test_"
        with patch("core.market_data.PRICE_CACHE_DIR", nonexistent_cache):
            demo = run_committee_demonstration()
            pre_hist = demo["trade_impact"].pre_analytics["historical_trailing"]
            self.assertIn("COMMITTED_AUDIT_SNAPSHOT", pre_hist["source_mode"])
            # Max drawdown requires raw series and must be None (not fabricated) when cache is absent
            self.assertIsNone(pre_hist["historical_max_drawdown_pct"])
            self.assertTrue(demo["trade_impact"].reconciliation_ok)
            self.assertTrue(demo["bridge_comparison"]["post_stress"]["corporate_validation_passed"])

    def test_corrective_sell_accounts_for_transaction_costs_and_unrounded_weight(self) -> None:
        from ui.state import build_default_demo_portfolio
        base = build_default_demo_portfolio()
        # Selling exact pre-trade $20,000 AAPL excess leaves $80,000 / $999,980 = 8.00016% > 8.00%
        t_exact_20k = simulate_trade(base, "SELL", "AAPL", amount=20_000.0, amount_mode="dollars")
        m6_20k = next(r for r in t_exact_20k.post_mandate["rules"] if r["rule_id"] == "M6_DIRECT_ISSUER_CAP")
        self.assertEqual(m6_20k["status"], "FAIL")

        # Selling $20,010 brings AAPL below 8.00% after $20.01 tx cost
        t_clear = simulate_trade(base, "SELL", "AAPL", amount=20_010.0, amount_mode="dollars")
        m6_clear = next(r for r in t_clear.post_mandate["rules"] if r["rule_id"] == "M6_DIRECT_ISSUER_CAP")
        self.assertEqual(m6_clear["status"], "PASS")

    def test_cash_flow_withdrawals_and_contributions_reconcile(self) -> None:
        from core.trade_simulator import run_withdrawal_sensitivity_table, simulate_cash_flow
        from ui.state import build_default_demo_portfolio

        base = build_default_demo_portfolio()

        # 1. Proportional $250,000 withdrawal preserves weights identically
        w_prop = simulate_cash_flow(base, "WITHDRAWAL", 250_000.0, "PROPORTIONAL")
        self.assertTrue(w_prop.reconciliation_ok)
        self.assertTrue(w_prop.weights_invariant)
        self.assertEqual(w_prop.net_external_cash_flow_usd, -250_000.0)
        self.assertAlmostEqual(w_prop.deltas["expected_return_pp"], 0.0, places=3)
        self.assertAlmostEqual(w_prop.deltas["volatility_pp"], 0.0, places=3)
        self.assertAlmostEqual(
            w_prop.post_analytics["total_value"],
            1_000_000.0 - 250_000.0 - w_prop.transaction_cost_usd,
            places=2,
        )

        # 2. Cash-first $250,000 withdrawal drains $100k cash then liquidates $150k risky holdings
        w_cf = simulate_cash_flow(base, "WITHDRAWAL", 250_000.0, "CASH_FIRST")
        self.assertTrue(w_cf.reconciliation_ok)
        self.assertFalse(w_cf.weights_invariant)
        self.assertAlmostEqual(w_cf.post_analytics["cash_balance"], 0.0, places=2)
        self.assertGreater(w_cf.deltas["expected_return_pp"], 0.0)
        self.assertGreater(w_cf.deltas["volatility_pp"], 0.0)
        m6_cf = next(r for r in w_cf.post_mandate["rules"] if r["rule_id"] == "M6_DIRECT_ISSUER_CAP")
        self.assertEqual(m6_cf["status"], "FAIL")
        self.assertGreater(float(str(m6_cf["actual"]).rstrip("%")), 10.0)

        # 3. Selected holdings $250,000 withdrawal ($100k CASH + $150k SPY)
        w_sel = simulate_cash_flow(base, "WITHDRAWAL", 250_000.0, "SELECTED", selected_amounts={"CASH": 100_000.0, "SPY": 150_000.0})
        self.assertTrue(w_sel.reconciliation_ok)
        self.assertAlmostEqual(w_sel.post_analytics["cash_balance"], 0.0, places=2)

        # 4. $100,000 contributions (CASH & PROPORTIONAL & SELECTED)
        c_cash = simulate_cash_flow(base, "CONTRIBUTION", 100_000.0, "CASH")
        self.assertTrue(c_cash.reconciliation_ok)
        self.assertEqual(c_cash.net_external_cash_flow_usd, 100_000.0)
        self.assertAlmostEqual(c_cash.post_analytics["cash_balance"], 200_000.0, places=2)

        c_prop = simulate_cash_flow(base, "CONTRIBUTION", 100_000.0, "PROPORTIONAL")
        self.assertTrue(c_prop.reconciliation_ok)
        self.assertTrue(c_prop.weights_invariant)

        c_sel = simulate_cash_flow(base, "CONTRIBUTION", 100_000.0, "SELECTED", selected_amounts={"IEF": 80_000.0, "CASH": 20_000.0})
        self.assertTrue(c_sel.reconciliation_ok)

        # 5. Bounds checks
        with self.assertRaises(ValueError):
            simulate_cash_flow(base, "WITHDRAWAL", 0.0, "PROPORTIONAL")
        with self.assertRaises(ValueError):
            simulate_cash_flow(base, "WITHDRAWAL", 1_500_000.0, "PROPORTIONAL")
        with self.assertRaises(ValueError):
            simulate_cash_flow(base, "WITHDRAWAL", 250_000.0, "SELECTED", selected_amounts={"CASH": 150_000.0, "SPY": 100_000.0})

        # 6. Multi-tier sensitivity table
        sens = run_withdrawal_sensitivity_table(base, (50_000.0, 100_000.0, 250_000.0, 500_000.0), "PROPORTIONAL")
        self.assertEqual(len(sens), 4)
        self.assertTrue(all(r["status"] == "OK" for r in sens))
        self.assertGreater(sens[0]["expected_dollar_gain_usd"], sens[-1]["expected_dollar_gain_usd"])
        self.assertGreater(sens[0]["var_95_usd"], sens[-1]["var_95_usd"])

    def test_fcfe_gap_independent_and_market_intel_isolated(self) -> None:
        from unittest.mock import patch
        from core.corporate_dcf import value_company
        from core.market_intel import build_external_research_links, fetch_yfinance_headlines

        iren = value_company("IREN")
        expected_fcfe_gap = round(((iren.fcfe_base_per_share / iren.market_price) - 1.0) * 100.0, 2)
        self.assertAlmostEqual(iren.fcfe_upside_downside_pct, expected_fcfe_gap, places=2)
        self.assertNotAlmostEqual(iren.fcfe_upside_downside_pct, iren.dcf_upside_downside_pct, places=2)

        jpm = value_company("JPM")
        self.assertIsNone(jpm.fcfe_upside_downside_pct)

        links = build_external_research_links("AAPL")
        self.assertIn("finance.yahoo.com/quote/AAPL/news", links["yahoo_news"])
        self.assertIn("sec.gov/edgar/browse", links["sec_edgar"])

        with patch("yfinance.Ticker", side_effect=RuntimeError("offline mock")):
            fb = fetch_yfinance_headlines("IREN")
            self.assertEqual(fb["status"], "UNAVAILABLE")
            self.assertEqual(fb["headlines"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
