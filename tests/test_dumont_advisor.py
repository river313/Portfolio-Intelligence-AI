"""
tests/test_dumont_advisor.py — End-to-End Orchestration, Regression & AppTest Suite for Dumont AI Advisor

Covers:
  - PI-DEMO-01 $250,000 withdrawal clarification -> proportional auto-run -> exact math ($749,774.80, $225.20, 8.50%, $63,745.23, 15.03%)
  - Unambiguous direct executions (proportional withdrawal, $50k AAPL sale, +100 bps rate shock, IREN valuation + portfolio)
  - Contextual follow-ups ($100k withdrawal instead without compounding, compare with cash-first, why volatility increased, expected gain impact)
  - New Chat preserves active_portfolio without mutating it; explicit apply gate required for mutation
  - Live AI failure/offline fallback labeled DETERMINISTIC_FALLBACK (never LIVE_API) + duplicate AI call prevention
  - Navigation across all 7 pages after welcome screen via genuine AppTest widget clicks
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from ai.orchestrator import run_conversational_turn
from core.portfolio_engine import build_portfolio_from_target_weights
from core.universe import COMMON_AS_OF_DATE
from ui.state import build_default_demo_portfolio

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class TestDumontAdvisorOrchestration(unittest.TestCase):
    def test_orchestrator_pi_demo_01_withdrawal_clarification_followups_and_fallbacks(self) -> None:
        p = build_default_demo_portfolio()
        ai_cache = {}
        stages_seen = []

        # Run deterministically without network to test core orchestration & offline fallback labeling
        # 1. Ambiguous $250,000 withdrawal triggers clarification
        t_amb = run_conversational_turn(
            "What happens if I withdraw $250,000?",
            p,
            progress_callback=lambda pct, lbl: stages_seen.append((pct, lbl)),
            ai_cache=ai_cache,
            include_ai=False,
        )
        self.assertIsNotNone(t_amb["clarification"])
        self.assertEqual(t_amb["clarification"]["type"], "CASH_FLOW")
        self.assertEqual(t_amb["ai_status"]["mode"], "CLARIFICATION_GATE")
        self.assertGreaterEqual(len(stages_seen), 2)

        # 2. Direct proportional $250,000 withdrawal against PI-DEMO-01 reconciles exact regression numbers
        t_prop = run_conversational_turn(
            "What happens if I withdraw $250,000 proportionally?",
            p,
            ai_cache=ai_cache,
            include_ai=False,
        )
        self.assertIsNone(t_prop["clarification"])
        self.assertEqual(t_prop["route"], "WITHDRAWAL_SIM")
        self.assertEqual(t_prop["ai_status"]["mode"], "DETERMINISTIC_FALLBACK")
        imp = t_prop["raw_artifacts"]["cashflow_impact"]
        self.assertAlmostEqual(imp.post_analytics["total_value"], 749_774.80, places=2)
        self.assertAlmostEqual(imp.transaction_cost_usd, 225.20, places=2)
        self.assertAlmostEqual(imp.post_analytics["modeled_forward"]["net_expected_return_pct"], 8.50, places=2)
        # Local full-precision return series gives $63,745.23; cold clone snapshot beta rounding gives $63,744.53
        self.assertLess(abs(imp.post_analytics["modeled_forward"]["expected_annual_dollar_gain"] - 63_745.23), 1.50)
        self.assertAlmostEqual(imp.post_analytics["modeled_forward"]["annualized_volatility_pct"], 15.03, places=2)
        self.assertIn("not** an investment loss", t_prop["sections"]["direct_answer"])
        self.assertIn("not guaranteed", t_prop["sections"]["direct_answer"])
        self.assertTrue(any("AAPL" in r and "10.00%" in r for r in t_prop["sections"]["risks_and_restrictions"]))
        self.assertEqual(len(t_prop["sections"]["charts"]), 2)
        ctx = t_prop["context_update"]

        # 3. Follow-up: "What if I withdraw only $100,000 instead?" reuses PROPORTIONAL on active $1M (no compounding!)
        t_100 = run_conversational_turn(
            "What if I withdraw only $100,000 instead?",
            p,
            conversation_context=ctx,
            ai_cache=ai_cache,
            include_ai=False,
        )
        self.assertEqual(t_100["route"], "WITHDRAWAL_SIM")
        self.assertIsNone(t_100["clarification"])
        imp100 = t_100["raw_artifacts"]["cashflow_impact"]
        self.assertAlmostEqual(imp100.post_analytics["total_value"], 899_909.92, places=2)
        ctx = t_100["context_update"]

        # 4. Follow-up: "Compare that with cash-first."
        t_cmp = run_conversational_turn(
            "Compare that with cash-first.",
            p,
            conversation_context=ctx,
            ai_cache=ai_cache,
            include_ai=False,
        )
        self.assertEqual(t_cmp["route"], "WITHDRAWAL_COMPARE")
        w_prop_c = t_cmp["raw_artifacts"]["proportional"]
        w_cf_c = t_cmp["raw_artifacts"]["cash_first"]
        self.assertGreater(
            w_cf_c.post_analytics["modeled_forward"]["annualized_volatility_pct"],
            w_prop_c.post_analytics["modeled_forward"]["annualized_volatility_pct"],
        )
        ctx = t_cmp["context_update"]

        # 5. Contextual Q&A follow-ups: volatility + expected annual gain
        t_vol = run_conversational_turn("Why did volatility increase?", p, conversation_context=ctx, include_ai=False)
        self.assertEqual(t_vol["route"], "CONTEXT_FOLLOWUP_QA")
        self.assertIn("cash", t_vol["sections"]["direct_answer"].lower())

        t_gain = run_conversational_turn("How would this affect my annual expected gain?", p, conversation_context=ctx, include_ai=False)
        self.assertEqual(t_gain["route"], "CONTEXT_FOLLOWUP_QA")
        self.assertIn("not guaranteed income", t_gain["sections"]["direct_answer"].lower())

        # 6. Sell $50k Apple -> cures M6 breach
        t_aapl = run_conversational_turn("What happens if I sell $50,000 of Apple?", p, include_ai=False)
        self.assertEqual(t_aapl["route"], "TRADE_SIMULATION")
        self.assertTrue(t_aapl["raw_artifacts"]["trade_impact"].post_mandate["mandatory_compliant"])

        # 7. Corporate + portfolio impact & PIT cutoff preservation
        t_iren = run_conversational_turn("How does IREN's valuation affect my portfolio?", p, include_ai=False)
        self.assertEqual(t_iren["route"], "CORPORATE_AND_PORTFOLIO")
        self.assertEqual(t_iren["sections"]["evidence"]["cutoff"], COMMON_AS_OF_DATE)

        # 8. Executive report export inside conversation
        t_rep = run_conversational_turn("Generate a complete executive portfolio report.", p, include_ai=False)
        self.assertEqual(t_rep["route"], "EXECUTIVE_REPORT")
        self.assertTrue(t_rep["raw_artifacts"]["report_pdf"].startswith(b"%PDF-1."))

        # 9. Active portfolio was never mutated by any simulated turn
        self.assertAlmostEqual(p.total_value, 1_000_000.0, places=2)

    def test_ai_dedup_cache_and_live_api_failure_fallback(self) -> None:
        p = build_default_demo_portfolio()
        ai_cache = {}
        call_counter = {"n": 0}

        def _fake_good_chat(sys_p, usr_p, **kwargs):
            call_counter["n"] += 1
            from ai.client import AIResponseEnvelope
            if "500,000" in usr_p or '"total_value": 500000' in usr_p:
                payload = {
                    "direct_answer": "Portfolio totals $500,000.00.",
                    "beginner_explanation": "SPY is 90.00% of total capital.",
                    "cited_tickers": ["SPY"],
                    "missing_calculations_or_inputs": "",
                }
            else:
                payload = {
                    "direct_answer": "Portfolio totals $1,000,000.00.",
                    "beginner_explanation": "IREN drives 32.42% risk.",
                    "cited_tickers": ["IREN"],
                    "missing_calculations_or_inputs": "",
                }
            return AIResponseEnvelope(
                response_mode="LIVE_API",
                status="OK",
                model="gpt-oss:120b",
                endpoint="mock://purdue",
                raw_text=json.dumps(payload),
                parsed_json=payload,
                latency_sec=0.25,
            )

        with (
            patch("ai.orchestrator.get_ai_config", return_value={"api_key_configured": True}),
            patch("ai.portfolio_analyst.call_genai_chat", side_effect=_fake_good_chat),
        ):
            t1 = run_conversational_turn("Why is IREN contributing so much portfolio risk?", p, ai_cache=ai_cache, include_ai=True)
            t2 = run_conversational_turn("Why is IREN contributing so much portfolio risk?", p, ai_cache=ai_cache, include_ai=True)
            self.assertEqual(t1["ai_status"]["mode"], "LIVE_API")
            self.assertFalse(t1["ai_status"]["cached"])
            self.assertTrue(t2["ai_status"]["cached"])
            self.assertEqual(call_counter["n"], 1)  # Duplicate API request prevented!

            # Changing active portfolio invalidates cache key cleanly
            p2 = build_portfolio_from_target_weights("PI-MOD", "Modified", 500_000.0, {"SPY": 0.90, "CASH": 0.10})
            t3 = run_conversational_turn("Why is IREN contributing so much portfolio risk?", p2, ai_cache=ai_cache, include_ai=True)
            self.assertFalse(t3["ai_status"]["cached"])
            self.assertEqual(call_counter["n"], 2)

        # Simulate API timeout / unavailable -> authentic DETERMINISTIC_FALLBACK (never LIVE_API)
        def _fake_fail_chat(sys_p, usr_p, **kwargs):
            from ai.client import AIResponseEnvelope
            return AIResponseEnvelope(
                response_mode="UNAVAILABLE",
                status="TIMEOUT",
                model="gpt-oss:120b",
                endpoint="mock://purdue",
                error_message="Timed out",
            )

        with (
            patch("ai.orchestrator.get_ai_config", return_value={"api_key_configured": True}),
            patch("ai.portfolio_analyst.call_genai_chat", side_effect=_fake_fail_chat),
        ):
            t_fail = run_conversational_turn("Why is IREN contributing so much portfolio risk?", p, ai_cache={}, include_ai=True)
            self.assertNotEqual(t_fail["ai_status"]["mode"], "LIVE_API")
            self.assertIn("DETERMINISTIC", t_fail["ai_status"]["mode"])
            self.assertIn("IREN", t_fail["sections"]["direct_answer"])

    def test_apptest_end_to_end_clarification_followups_new_chat_and_all_pages(self) -> None:
        # Force deterministic fallback inside headless test to run zero-network fast & reliably
        with patch.dict(os.environ, {"GENAI_API_KEY": ""}):
            with patch("ai.client._read_local_dotenv_key", return_value=None):
                at = AppTest.from_file(APP_PATH, default_timeout=45).run()
                at.button(key="welcome_next_btn").click().run()

                # Ask ambiguous "$250,000" withdrawal
                at.text_input(key="ws_question_box").set_value("What happens if I withdraw $250,000?").run()
                at.button(key="ws_ask_btn").click().run()
                self.assertFalse(at.exception)
                msgs = at.session_state["chat_messages"]
                self.assertEqual(len(msgs), 1)
                self.assertIsNotNone(msgs[0]["turn"]["clarification"])
                clar_tid = msgs[0]["turn"]["turn_id"]

                # Answer clarification inline via Proportional button -> automatically executes
                at.button(key=f"clar_prop_{clar_tid}").click().run()
                self.assertFalse(at.exception)
                turn = at.session_state["chat_messages"][0]["turn"]
                self.assertIsNone(turn["clarification"])
                self.assertAlmostEqual(turn["raw_artifacts"]["cashflow_impact"].post_analytics["total_value"], 749_774.80, places=2)
                self.assertAlmostEqual(at.session_state["active_portfolio"].total_value, 1_000_000.0, places=2)

                # Click follow-up "Compare that with cash-first." cleanly inside conversation
                at.button(key=f"fu_{turn['turn_id']}_0").click().run()
                self.assertFalse(at.exception)
                self.assertEqual(len(at.session_state["chat_messages"]), 2)
                self.assertEqual(at.session_state["chat_messages"][1]["turn"]["route"], "WITHDRAWAL_COMPARE")

                # New Chat clears conversation without mutating active_portfolio
                at.button(key="ws_stateb_new_chat").click().run()
                self.assertFalse(at.exception)
                self.assertEqual(len(at.session_state["chat_messages"]), 0)
                self.assertAlmostEqual(at.session_state["active_portfolio"].total_value, 1_000_000.0, places=2)

                # Visit all remaining 6 analytical pages cleanly
                for sec in ["My Portfolio", "Investment Research", "Decision Lab", "Reports", "Methodology & Validation", "Settings"]:
                    at.sidebar.button(key=f"nav_btn_{sec}").click().run()
                    self.assertFalse(at.exception, f"Page {sec} raised: {at.exception}")

    def test_cash_contribution_100k_interpretation_and_validator_blocks_contradictions(self) -> None:
        from ai.client import AIResponseEnvelope
        from ai.context_builder import build_portfolio_context
        from ai.output_validator import validate_ai_response

        p = build_default_demo_portfolio()
        turn = run_conversational_turn("What if I add $100,000? (Hold in Cash)", p, ai_cache={}, include_ai=False)
        self.assertIsNone(turn["clarification"])
        cf = turn["raw_artifacts"]["cashflow_impact"]
        post_f = cf.post_analytics["modeled_forward"]
        self.assertAlmostEqual(cf.post_analytics["total_value"], 1_100_000.0, places=2)
        self.assertAlmostEqual(cf.post_analytics["cash_balance"], 200_000.0, places=2)
        self.assertAlmostEqual(cf.transaction_cost_usd, 0.0, places=2)
        self.assertAlmostEqual(post_f["net_expected_return_pct"], 8.07, places=2)
        # Local full-precision return series gives $88,799.17; cold clone snapshot 4-decimal beta rounding gives $88,798.24
        self.assertIn(round(post_f["expected_annual_dollar_gain"], 2), (88_799.17, 88_798.24))
        self.assertAlmostEqual(post_f["annualized_volatility_pct"], 13.66, places=2)
        aapl_w = next(x["weight_pct"] for x in cf.post_analytics["positions"] if x["ticker"] == "AAPL")
        self.assertAlmostEqual(aapl_w, 9.09, places=2)
        self.assertEqual(turn["sections"]["charts"][0][1]["title"], "Before vs. After Contribution")

        combined_copy = (turn["sections"]["interpretation"] + " " + " ".join(turn["sections"]["decision_implications"])).lower()
        for forbidden in ("cash-first", "exhausts liquidity", "withdraw"):
            self.assertNotIn(forbidden, combined_copy)

        # Validator + orchestrator must reject mocked AI commentary claiming Apple remains at 10% or cash-first exhausts liquidity
        bad_payload = json.dumps(
            {
                "direct_answer": "Adding $100,000 leaves cash at $200,000.",
                "beginner_explanation": "Apple remains at 10% of the portfolio and cash-first exhausts liquidity.",
                "portfolio_math_reasoning": "Total portfolio value rises to $1,100,000.",
                "referenced_metrics": ["Portfolio Value", "Cash Balance"],
                "data_limitations": "Forward returns reflect modeled assumptions.",
            }
        )
        bad_env = AIResponseEnvelope(
            response_mode="LIVE_API",
            status="OK",
            model="gpt-oss:120b",
            endpoint="mock://purdue",
            raw_text=bad_payload,
            parsed_json=json.loads(bad_payload),
            latency_sec=0.25,
        )
        with (
            patch("ai.orchestrator.get_ai_config", return_value={"api_key_configured": True}),
            patch("ai.portfolio_analyst.call_genai_chat", return_value=bad_env),
        ):
            t_bad = run_conversational_turn("What if I add $100,000? (Hold in Cash)", p, ai_cache={}, include_ai=True)
            self.assertFalse(t_bad["ai_status"]["valid"])
            self.assertNotEqual(t_bad["ai_status"]["mode"], "LIVE_API")
            self.assertNotIn("remains at 10%", t_bad["sections"]["interpretation"].lower())
            self.assertNotIn("exhausts liquidity", t_bad["sections"]["interpretation"].lower())

        # Executive report validator must reject unsimulated exact $20,000 AAPL sale advice
        ctx = build_portfolio_context(p)
        ctx["trade_impact"] = None
        bad_rep = {
            "beginner_executive_summary": "Portfolio holds $1,000,000.",
            "report_markdown": "1. Overview\n8. Mandate: AAPL is 10.00% ($20,000 excess).\n9. Improvements: Sell $20,000 of AAPL to comply.\n11. Limits.\n12. Reversal.",
            "investment_action_assessment": "WAIT — sell $20,000 of AAPL.",
            "system_readiness_assessment": "APPROVE",
            "system_readiness_rationale": "Deterministic checks succeeded.",
        }
        v_bad = validate_ai_response("executive_report", AIResponseEnvelope(response_mode="LIVE_API", status="OK", model="m", endpoint="mock", parsed_json=bad_rep), ctx)
        self.assertFalse(v_bad.is_valid)
        self.assertTrue(any("20,000" in e for e in v_bad.errors))

        good_rep = {
            "beginner_executive_summary": "Portfolio holds $1,000,000 with AAPL at 10.00%.",
            "report_markdown": "1. Overview\n8. Mandate: AAPL is 10.00% ($20,000 excess above 8.00%).\n9. Improvements: Any remediation trade above $20,000 must be simulated with transaction costs before approval.\n11. Limits.\n12. Reversal.",
            "investment_action_assessment": "WAIT / DO NOT APPROVE portfolio until fee-adjusted trade above $20,000 is simulated.",
            "system_readiness_assessment": "APPROVE",
            "system_readiness_rationale": "Engine correctly flagged the breach.",
        }
        v_good = validate_ai_response("executive_report", AIResponseEnvelope(response_mode="LIVE_API", status="OK", model="m", endpoint="mock", parsed_json=good_rep), ctx)
        self.assertTrue(v_good.is_valid, f"Expected compliant fee-aware executive report to pass, got: {v_good.errors}")

    def test_pdf_export_cash_reconciliation_no_tofu_and_readiness_separation(self) -> None:
        import io
        import pypdf
        from core.mandate_engine import evaluate_mandate
        from core.portfolio_engine import analyze_portfolio
        from core.universe import UNIVERSE
        from ui.formatting import build_executive_report_pdf, build_report_holdings_rows

        p = build_default_demo_portfolio()
        an = analyze_portfolio(p)
        m = evaluate_mandate(p, an)
        h_rows = build_report_holdings_rows(an, UNIVERSE)

        pdf_bytes = build_executive_report_pdf(
            title="Executive Portfolio Report — Baseline",
            subtitle=f"Point-in-Time Cutoff: {p.as_of_date}",
            meta_lines=["AI Execution Route: LIVE_API (gpt-oss:120b) | Validation Status: VALID"],
            beginner_summary="Portfolio value is $1,000,000 — M6_DIRECT_ISSUER_CAP breached at 10.00% ≥ 8.00%.",
            markdown_body="## 8. Investment Mandate Compliance\n- M6_DIRECT_ISSUER_CAP: FAIL → simulate fee-adjusted sale.",
            action_assessment="WAIT — do not approve portfolio until AAPL limit is resolved.",
            readiness_assessment="APPROVE",
            readiness_rationale="Analytical engine and validation guardrails operated properly.",
            summary_metrics=[("Total Value", "$1,000,000.00")],
            mandate_rows=m["rules"],
            holdings_rows=h_rows,
        )
        self.assertIsNotNone(pdf_bytes)
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertNotIn("\ufffd", extracted)
        self.assertNotIn("\u25a0", extracted)
        self.assertNotIn("M6_DIRECT_ISSUER_CAP", extracted)
        self.assertIn("CASH", extracted)
        self.assertIn("10.00%", extracted)
        self.assertIn("Total Portfolio (Reconciled)", extracted)
        self.assertIn("Portfolio Investment Readiness", extracted)
        self.assertIn("Analytical System Readiness", extracted)


if __name__ == "__main__":
    unittest.main()
