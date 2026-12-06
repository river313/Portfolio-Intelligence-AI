"""
tests/fixtures/synthetic_fixture.py — Explicitly Labeled Synthetic Unit-Test Fixtures

IMPORTANT: Everything in this module is a SYNTHETIC TEST FIXTURE created solely
for independent known-answer verification of mathematical formulas. It is NEVER
used as real market data or substituted into production analyses.
"""

from __future__ import annotations

IS_SYNTHETIC_TEST_FIXTURE = True

# Synthetic 5-year pro-forma cash flow benchmark (hand-verified)
SYNTHETIC_DCF_PROFILE = {
    "ticker": "SYNTH",
    "years": [2027, 2028, 2029, 2030, 2031],
    "opening_bs": {
        "cash": 20.0,
        "term_debt": 50.0,
    },
    "params": {
        "wacc": 0.10,
        "terminal_growth": 0.02,
        "shares_outstanding": 10.0,
        "nol_balance_start": 0.0,
        "tax_rate_normalized": 0.20,
        "min_cash": 5.0,
    },
    # Hand-picked EBIT/Depr/CapEx/dNWC so FCFF = [10, 11, 12, 13, 14]
    # EBIT = [15, 16.25, 17.5, 18.75, 20], 20% unlevered tax = [3, 3.25, 3.5, 3.75, 4]
    # NOPAT = [12, 13, 14, 15, 16], Depr = 4, CapEx = 6, dNWC = 0 -> FCFF = [10, 11, 12, 13, 14]
    "is_list": [
        {"year": 2027, "operating_income": 15.00, "depreciation": 4.0, "tax_levered": 2.5},
        {"year": 2028, "operating_income": 16.25, "depreciation": 4.0, "tax_levered": 2.7},
        {"year": 2029, "operating_income": 17.50, "depreciation": 4.0, "tax_levered": 3.0},
        {"year": 2030, "operating_income": 18.75, "depreciation": 4.0, "tax_levered": 3.2},
        {"year": 2031, "operating_income": 20.00, "depreciation": 4.0, "tax_levered": 3.5},
    ],
    "cf_list": [
        {"capex": 6.0, "delta_ar": 0.0, "delta_inv": 0.0, "delta_other_assets": 0.0, "delta_ap": 0.0, "delta_deferred_rev": 0.0, "delta_other_liab": 0.0},
        {"capex": 6.0, "delta_ar": 0.0, "delta_inv": 0.0, "delta_other_assets": 0.0, "delta_ap": 0.0, "delta_deferred_rev": 0.0, "delta_other_liab": 0.0},
        {"capex": 6.0, "delta_ar": 0.0, "delta_inv": 0.0, "delta_other_assets": 0.0, "delta_ap": 0.0, "delta_deferred_rev": 0.0, "delta_other_liab": 0.0},
        {"capex": 6.0, "delta_ar": 0.0, "delta_inv": 0.0, "delta_other_assets": 0.0, "delta_ap": 0.0, "delta_deferred_rev": 0.0, "delta_other_liab": 0.0},
        {"capex": 6.0, "delta_ar": 0.0, "delta_inv": 0.0, "delta_other_assets": 0.0, "delta_ap": 0.0, "delta_deferred_rev": 0.0, "delta_other_liab": 0.0},
    ],
    "checks": [
        {"year": y, "gap": 0.0, "min_cash_pass": True, "cash": 20.0}
        for y in [2027, 2028, 2029, 2030, 2031]
    ],
}

# Synthetic 2-asset + cash covariance fixture (hand-verified)
SYNTHETIC_COV_FIXTURE = {
    "weights_with_cash": [0.20, 0.50, 0.30],  # CASH, Asset A, Asset B
    "volatilities_risky": [0.20, 0.10],
    "correlation_risky": [[1.0, 0.5], [0.5, 1.0]],
    # Hand calculation:
    # var = 0.5^2 * 0.2^2 + 0.3^2 * 0.1^2 + 2 * 0.5 * 0.3 * 0.5 * 0.2 * 0.1
    #     = 0.01 + 0.0009 + 0.003 = 0.0139
    # sigma = sqrt(0.0139) = 0.11789826122551595
    "expected_volatility": 0.11789826122551595,
}
