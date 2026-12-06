"""
tests/test_phase2a_data.py — Phase 2A Data, Snapshot & Model Foundation Validation
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.models import Holding, MandateConstraints, Portfolio, TransactionRequest
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, SUPPORTED_EQUITIES, SUPPORTED_FUNDS, UNIVERSE


class TestPhase2AFoundation(unittest.TestCase):
    def test_universe_completeness_and_jpm_dcf_guard(self) -> None:
        self.assertEqual(COMMON_AS_OF_DATE, "2026-12-04")
        for ticker in ["CASH"] + SUPPORTED_EQUITIES + SUPPORTED_FUNDS:
            self.assertIn(ticker, UNIVERSE)

        self.assertTrue(UNIVERSE["IREN"].capabilities.dcf_valuation)
        self.assertTrue(UNIVERSE["AAPL"].capabilities.dcf_valuation)
        self.assertFalse(UNIVERSE["JPM"].capabilities.dcf_valuation)
        self.assertIn("Financial", UNIVERSE["JPM"].capabilities.dcf_status_label)

        for fund in SUPPORTED_FUNDS:
            self.assertTrue(UNIVERSE[fund].exempt_from_issuer_limit)
            self.assertFalse(UNIVERSE[fund].capabilities.dcf_valuation)

    def test_portfolio_models_and_presets(self) -> None:
        p = Portfolio(
            portfolio_id="test",
            name="Test Portfolio",
            as_of_date=COMMON_AS_OF_DATE,
            cash_balance=20000.0,
            holdings=[
                Holding(
                    ticker="SPY",
                    quantity=100.0,
                    market_price=700.0,
                    asset_class="equity",
                    sector="Broad Equity",
                    issuer="Diversified Fund",
                    exempt_from_issuer_limit=True,
                ),
                Holding(
                    ticker="IEF",
                    quantity=100.0,
                    market_price=100.0,
                    asset_class="sovereign_bond",
                    sector="Treasuries",
                    issuer="U.S. Treasury",
                    exempt_from_issuer_limit=True,
                    reserve_eligible=True,
                ),
            ],
            constraints=MandateConstraints(),
        )
        self.assertAlmostEqual(p.total_value, 100000.0)
        weights = p.weights_by_ticker()
        self.assertAlmostEqual(sum(weights.values()), 1.0)
        self.assertAlmostEqual(weights["CASH"], 0.20)
        self.assertAlmostEqual(weights["SPY"], 0.70)
        self.assertAlmostEqual(weights["IEF"], 0.10)

        # Transaction validation guard
        bad_amt = TransactionRequest(action="BUY", ticker="AAPL", dollar_amount=-500.0)
        with self.assertRaises(ValueError):
            bad_amt.validate()

        bad_self_fund = TransactionRequest(
            action="BUY", ticker="AAPL", dollar_amount=1000.0, funding_source="SELL_HOLDING", funding_ticker="AAPL"
        )
        with self.assertRaises(ValueError):
            bad_self_fund.validate()

        # Validate preset JSONs
        meridian = json.loads((ROOT / "data" / "portfolios" / "meridian_reserve_preset.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(sum(meridian["target_weights"].values()), 1.0)
        indiv = json.loads((ROOT / "data" / "portfolios" / "individual_balanced_preset.json").read_text(encoding="utf-8"))
        self.assertGreater(indiv["cash_balance_usd"], 0.0)
        self.assertGreater(len(indiv["holdings_quantities"]), 0)

    def test_sec_edgar_snapshots_and_jpm_capex_gap(self) -> None:
        manifest = json.loads((ROOT / "data" / "snapshots" / "data_snapshot_manifest.json").read_text(encoding="utf-8"))
        sec = manifest["sec_snapshots"]
        for eq in SUPPORTED_EQUITIES:
            self.assertIn(eq, sec)
            cik = sec[eq]["cik"]
            facts_path = ROOT / "data" / "snapshots" / "sec" / f"CIK{cik}.json"
            self.assertTrue(facts_path.exists(), f"Missing SEC facts for {eq}")
            self.assertGreater(sec[eq]["us_gaap_tag_count"], 300)
            self.assertLessEqual(sec[eq]["latest_annual_filing"]["filing_date"], COMMON_AS_OF_DATE)

        # Verify IREN IFRS history tag presence
        self.assertGreater(sec["IREN"]["ifrs_tag_count"], 0)

        # Verify JPM industrial CapEx absence in US-GAAP facts
        jpm_facts = json.loads((ROOT / "data" / "snapshots" / "sec" / "CIK0000019617.json").read_text(encoding="utf-8"))
        jpm_gaap = jpm_facts.get("facts", {}).get("us-gaap", {})
        self.assertNotIn("PaymentsToAcquirePropertyPlantAndEquipment", jpm_gaap)
        self.assertNotIn("PaymentsToAcquireProductiveAssets", jpm_gaap)

    def test_disclosure_excerpts(self) -> None:
        for ticker in ["IREN", "AAPL"]:
            path = ROOT / "data" / "snapshots" / "disclosures" / f"{ticker}_10K_excerpts.json"
            self.assertTrue(path.exists())
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertLessEqual(doc["filing_date"], COMMON_AS_OF_DATE)
            self.assertTrue(doc["source_url"].startswith("https://www.sec.gov/Archives/"))
            total_chars = len(doc.get("item_1a_risk_factors_excerpt", "")) + len(doc.get("item_7_mda_excerpt", ""))
            self.assertGreater(total_chars, 5000)

    def test_macro_pit_snapshots_and_known_answer(self) -> None:
        # Project 2 known-answer check: DGS10 on 2026-10-05 -> 2026-10-02 = 5.28%
        p2_df = pd.read_csv(ROOT / "data" / "snapshots" / "macro" / "DGS10_alfred_2026-10-05.csv")
        p2_df = p2_df[p2_df[p2_df.columns[1]] != "."].copy()
        self.assertEqual(str(p2_df.iloc[-1, 0]), "2026-10-02")
        self.assertAlmostEqual(float(p2_df.iloc[-1, 1]), 5.28, places=2)

        for sid in ["DGS10", "FEDFUNDS", "CPIAUCSL"]:
            v_path = ROOT / "data" / "snapshots" / "macro" / f"{sid}_alfred_{COMMON_AS_OF_DATE}.csv"
            self.assertTrue(v_path.exists())
            df = pd.read_csv(v_path)
            df = df[df[df.columns[1]] != "."].copy()
            max_obs = str(df[df.columns[0]].max())
            self.assertLessEqual(max_obs, COMMON_AS_OF_DATE)

    def test_price_methodology_audit_and_psd_matrix(self) -> None:
        audit = json.loads((ROOT / "data" / "snapshots" / "price_methodology_audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["as_of_cutoff"], COMMON_AS_OF_DATE)
        self.assertLessEqual(audit["common_daily_window"]["end"], COMMON_AS_OF_DATE)
        self.assertEqual(audit["common_monthly_window"]["last_month_end"], "2026-11-30")
        self.assertEqual(audit["common_monthly_window"]["return_months"], 60)

        for t in ALL_MARKET_TICKERS:
            t_aud = audit["per_ticker_audit"][t]
            self.assertEqual(t_aud["na_count"], 0)
            self.assertLessEqual(t_aud["last_date"], COMMON_AS_OF_DATE)

        self.assertGreaterEqual(audit["per_ticker_audit"]["NVDA"]["split_events_in_window"], 2)

        # Verify 12x12 monthly correlation matrix mathematical validity (symmetry, unit diag, PSD)
        corr_dict = audit["monthly_return_correlation_matrix"]
        mat = np.array([[corr_dict[r][c] for c in ALL_MARKET_TICKERS] for r in ALL_MARKET_TICKERS], dtype=float)
        self.assertTrue(np.allclose(mat, mat.T, atol=1e-7))
        self.assertTrue(np.allclose(np.diag(mat), 1.0, atol=1e-7))
        self.assertGreaterEqual(float(mat.min()), -1.0)
        self.assertLessEqual(float(mat.max()), 1.0)
        min_eig = float(np.min(np.linalg.eigvalsh(mat)))
        self.assertGreaterEqual(min_eig, -1e-6)

    def test_credential_protection(self) -> None:
        env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("GENAI_API_KEY=", env_example)
        self.assertNotIn("Bearer ", env_example)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", gitignore)
        self.assertIn("data/cache/", gitignore)


if __name__ == "__main__":
    unittest.main(verbosity=2)
