"""
tests/test_independent_known_answers.py — Independent Known-Answer & Refusal Tests

Uses hand-calculated mathematical expectations (never computed via the tested function)
plus regression checks against verified Project 1/Project 2 benchmarks.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.corporate_dcf import (
    calculate_fcff_dcf,
    run_company_proforma,
    value_company,
)
from core.portfolio_engine import (
    calculate_covariance_matrix,
    calculate_downside_risk_metrics,
    calculate_portfolio_volatility,
    optimize_sleeves,
    validate_correlation_matrix,
)
from tests.fixtures.synthetic_fixture import SYNTHETIC_COV_FIXTURE, SYNTHETIC_DCF_PROFILE


class TestIndependentKnownAnswers(unittest.TestCase):
    def test_synthetic_fcff_dcf_hand_calculation(self) -> None:
        # Independent hand calculation for FCFF = [10, 11, 12, 13, 14], WACC = 10%, g = 2%:
        # PV(explicit) = 10/1.1 + 11/1.21 + 12/1.331 + 13/1.4641 + 14/1.61051
        expected_pv_exp = 10 / 1.1 + 11 / 1.1**2 + 12 / 1.1**3 + 13 / 1.1**4 + 14 / 1.1**5
        expected_tv5 = 14.0 * 1.02 / (0.10 - 0.02)  # 178.50
        expected_pv_tv = expected_tv5 / (1.1**5)     # 110.834419...
        expected_ev = expected_pv_exp + expected_pv_tv
        expected_eq = expected_ev + 20.0 - 50.0      # +Cash(20) - Debt(50)
        expected_vps = expected_eq / 10.0            # / 10 shares

        res = calculate_fcff_dcf(SYNTHETIC_DCF_PROFILE, use_unlevered_tax=True)
        self.assertAlmostEqual(res["pv_explicit_fcff"], round(expected_pv_exp, 2), places=2)
        self.assertAlmostEqual(res["terminal_value_fcff"], round(expected_tv5, 2), places=2)
        self.assertAlmostEqual(res["pv_tv_fcff"], round(expected_pv_tv, 2), places=2)
        self.assertAlmostEqual(res["enterprise_value"], round(expected_ev, 2), places=2)
        self.assertAlmostEqual(res["equity_value"], round(expected_eq, 2), places=2)
        self.assertAlmostEqual(res["value_per_share"], round(expected_vps, 2), places=2)

    def test_invalid_wacc_and_terminal_growth_refusal(self) -> None:
        with self.assertRaises(ValueError):
            calculate_fcff_dcf(SYNTHETIC_DCF_PROFILE, wacc=0.02, terminal_growth=0.02)
        with self.assertRaises(ValueError):
            calculate_fcff_dcf(SYNTHETIC_DCF_PROFILE, wacc=0.02, terminal_growth=0.03)
        with self.assertRaises(ValueError):
            calculate_fcff_dcf(SYNTHETIC_DCF_PROFILE, wacc=-0.05, terminal_growth=0.01)

    def test_iren_and_aapl_capex_and_operating_propagation_and_bs_articulation(self) -> None:
        for tk in ("IREN", "AAPL"):
            pf_base = run_company_proforma(tk)
            pf_capex_up = run_company_proforma(tk, custom_assumptions={"capex_multiplier": 1.20})
            pf_gm_up = run_company_proforma(tk, custom_assumptions={"gross_margin": pf_base["params"]["gross_margin"] + 0.03})

            # All 5 forecast years must articulate to Gap == 0.0000
            for pf in (pf_base, pf_capex_up, pf_gm_up):
                self.assertEqual(len(pf["checks"]), 5)
                for chk in pf["checks"]:
                    self.assertLessEqual(abs(chk["gap"]), 0.01)
                    self.assertTrue(chk["min_cash_pass"])

            # Verify CapEx multiplier propagates through PP&E, D&A, Ending Cash, and FCFF VPS
            self.assertNotAlmostEqual(pf_base["bs_list"][-1]["ppe"], pf_capex_up["bs_list"][-1]["ppe"])
            self.assertNotAlmostEqual(pf_base["is_list"][-1]["depreciation"], pf_capex_up["is_list"][-1]["depreciation"])
            self.assertNotAlmostEqual(pf_base["bs_list"][-1]["cash"], pf_capex_up["bs_list"][-1]["cash"])

            dcf_base = calculate_fcff_dcf(pf_base)
            dcf_capex_up = calculate_fcff_dcf(pf_capex_up)
            dcf_gm_up = calculate_fcff_dcf(pf_gm_up)
            self.assertLess(dcf_capex_up["value_per_share"], dcf_base["value_per_share"])
            self.assertGreater(dcf_gm_up["value_per_share"], dcf_base["value_per_share"])
            # Enterprise-to-equity bridge conservation
            self.assertAlmostEqual(
                dcf_base["enterprise_value"] + dcf_base["cash"] - dcf_base["debt"],
                dcf_base["equity_value"],
                places=1,
            )

    def test_broken_balance_sheet_and_liquidity_refusal(self) -> None:
        base = run_company_proforma("IREN")
        broken = run_company_proforma("IREN", broken_cash_year=2028, broken_cash_value=base["bs_list"][1]["cash"] + 500.0)
        with self.assertRaises(ValueError):
            calculate_fcff_dcf(broken)

        # Excessive CapEx (1.15x + Bear margin/rev) breaches $500M liquidity reserve in FY2031E -> must refuse
        bear_breach = run_company_proforma("IREN", {"gross_margin": 0.65, "revenue_growth_shift": -0.05, "capex_multiplier": 1.15})
        with self.assertRaises(ValueError):
            calculate_fcff_dcf(bear_breach)

    def test_jpm_and_deferred_dcf_refusal(self) -> None:
        jpm = value_company("JPM")
        self.assertFalse(jpm.dcf_supported)
        self.assertIsNone(jpm.fcff_base_per_share)
        self.assertIn("Financial Institution", jpm.refusal_reason or "")

        cost = value_company("COST")
        self.assertFalse(cost.dcf_supported)
        self.assertIsNone(cost.fcff_base_per_share)
        self.assertIn("unavailable", (cost.refusal_reason or "").lower())

    def test_synthetic_covariance_and_cash_handling(self) -> None:
        cov = calculate_covariance_matrix(SYNTHETIC_COV_FIXTURE["correlation_risky"], SYNTHETIC_COV_FIXTURE["volatilities_risky"])
        # Cash (20%) has zero volatility/covariance -> only risky weights [0.50, 0.30] enter covariance
        vol = calculate_portfolio_volatility(SYNTHETIC_COV_FIXTURE["weights_with_cash"][1:], cov)
        self.assertAlmostEqual(vol, SYNTHETIC_COV_FIXTURE["expected_volatility"], places=10)

        # Non-PSD correlation matrix must be rejected
        bad_psd = [
            [1.0, -0.9, -0.9],
            [-0.9, 1.0, -0.9],
            [-0.9, -0.9, 1.0],
        ]
        with self.assertRaises(ValueError):
            validate_correlation_matrix(bad_psd, 3)

    def test_downside_var_independent_math(self) -> None:
        # mu = 0.08, sigma = 0.16 -> 5th pct = 0.08 - 1.6448536269514722 * 0.16 = -0.18317658 -> -18.32%
        ds = calculate_downside_risk_metrics(0.08, 0.16, threshold=-0.10)
        self.assertAlmostEqual(ds["fifth_percentile_net_return_pct"], -18.32, places=2)
        self.assertAlmostEqual(ds["one_year_95_var_pct"], 18.32, places=2)

    def test_project2_legacy_gross_and_repaired_net_optimizer_benchmarks(self) -> None:
        from legacy_reused.project2_portfolio import DEFAULT_CORRELATION_MATRIX, DEFAULT_SLEEVES

        # Legacy Test A (gross hurdle, no advisory drag in hurdle check): [0, 20, 25, 55]
        res_gross = optimize_sleeves(
            DEFAULT_SLEEVES, DEFAULT_CORRELATION_MATRIX,
            objective_rate=0.065, min_reserve=0.03, advisory_fee_drag=0.0010, net_hurdle=False
        )
        self.assertTrue(res_gross["feasible"])
        self.assertEqual(res_gross["weights_pct"], [0.0, 20.0, 25.0, 55.0])
        self.assertAlmostEqual(res_gross["gross_expected_return_pct"], 6.51, places=2)
        self.assertAlmostEqual(res_gross["net_expected_return_pct"], 6.36, places=2)  # Fails 6.50% net!

        # Repaired Net Hurdle with 10 bps advisory drag: selects Portfolio D [0, 20, 20, 60] clearing 6.50% net!
        res_net = optimize_sleeves(
            DEFAULT_SLEEVES, DEFAULT_CORRELATION_MATRIX,
            objective_rate=0.065, min_reserve=0.03, advisory_fee_drag=0.0010, net_hurdle=True
        )
        self.assertTrue(res_net["feasible"])
        self.assertEqual(res_net["weights_pct"], [0.0, 20.0, 20.0, 60.0])
        self.assertAlmostEqual(res_net["net_expected_return_pct"], 6.51, places=2)
        self.assertAlmostEqual(res_net["volatility_pct"], 10.07, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
