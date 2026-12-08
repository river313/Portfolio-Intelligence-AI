"""
tests/test_ui_phase3.py — Verification Suite for Phase 3 Production Application & UI Architecture
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st

import app
from ai.client import AIResponseEnvelope
from ai.corporate_analyst import execute_confirmed_scenario_proposal
from ai.output_validator import ValidationReport
from core.corporate_dcf import calculate_fcff_dcf, run_company_proforma, run_dcf_sensitivity
from core.mandate_engine import get_mandate_presets
from core.models import ScenarioDefinition
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_target_weights,
    compute_portfolio_historical_series,
)
from core.scenario_bridge import run_corporate_to_portfolio_stress
from core.trade_simulator import simulate_trade
from ui import charts
from ui.formatting import (
    build_executive_report_pdf,
    fmt_bps,
    fmt_currency,
    fmt_millions,
    fmt_pct,
    fmt_pp,
    fmt_ratio,
    fmt_shares,
)
from ui.pages import (
    assistant,
    executive_report,
    overview,
    portfolio as portfolio_page,
    research,
    risk_center,
    trade_simulator,
    transparency,
)
from ui.state import (
    NAV_SECTIONS,
    build_default_demo_portfolio,
    ensure_session_state,
    get_slot_staleness,
    set_active_portfolio,
)


class _SessionDict(dict):
    """Minimal Streamlit-compatible SessionState dict for clean bare-mode testing."""

    def __getattr__(self, name: str):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value) -> None:
        self[name] = value


def _mock_ai_entry(portfolio_sig: str, parsed_json: dict, validated_scenarios=None) -> dict:
    env = AIResponseEnvelope(
        response_mode="TEST_MOCK",
        status="OK",
        model="gpt-oss:120b",
        endpoint="mock://local",
        raw_text=json.dumps(parsed_json),
        parsed_json=parsed_json,
        latency_sec=0.42,
    )
    val = ValidationReport(
        is_valid=True,
        status="VALID",
        validated_scenarios=validated_scenarios or [],
    )
    return {
        "portfolio_signature": portfolio_sig,
        "envelope": env,
        "validation": val,
        "manual_prompt_bundle": {},
        "ticker": parsed_json.get("target_ticker", "IREN"),
        "context": {"_raw_disclosures_for_validator": {"item_1a": "power pricing curtailment risk", "item_7": "expansion capital expenditure"}},
    }


class TestPhase3UIAndExtensions(unittest.TestCase):
    def test_mandate_presets_and_historical_series(self) -> None:
        presets = get_mandate_presets()
        self.assertIn("Custom Balanced Portfolio", presets)
        self.assertIn("Institutional Conservative Reserve", presets)
        self.assertIn("Growth & AI Innovation Mandate", presets)

        p = build_default_demo_portfolio()
        series = compute_portfolio_historical_series(p)
        self.assertIsInstance(series, dict)
        self.assertIn("available", series)
        if series["available"]:
            self.assertEqual(len(series["dates"]), len(series["portfolio_wealth"]))
            self.assertEqual(len(series["dates"]), len(series["portfolio_drawdown_pct"]))

        with patch("core.portfolio_engine.has_local_price_cache", return_value=False):
            fallback = compute_portfolio_historical_series(p)
            self.assertFalse(fallback["available"])
            self.assertEqual(fallback["dates"], [])

    def test_formatting_and_pdf_generation(self) -> None:
        self.assertEqual(fmt_currency(1250.5, 2, signed=True), "+$1,250.50")
        self.assertEqual(fmt_currency(None), "Unavailable")
        self.assertEqual(fmt_millions(2500.0, 1), "$2.5B")
        self.assertEqual(fmt_pct(5.125, 2, signed=True), "+5.12%")
        self.assertEqual(fmt_pp(-1.25, 2), "-1.25 pp")
        self.assertEqual(fmt_bps(12.34, 1), "12.3 bps")
        self.assertEqual(fmt_ratio(1.2345, 2), "1.23")
        self.assertEqual(fmt_shares(100.5, 2), "100.50")

        pdf_bytes = build_executive_report_pdf(
            title="Executive Portfolio Report — Test",
            subtitle="As-Of Cutoff 2026-12-04",
            meta_lines=["Route: TEST_MOCK | Validation: VALID"],
            beginner_summary="Balanced reserve and equity sleeve.",
            markdown_body="## 1. Executive Summary\n- Cash weight is 10.0%.\n- Equity sleeve is 65.0%.",
            action_assessment="No urgent trade required.",
            readiness_assessment="READY WITH DISCLOSURES",
            readiness_rationale="All deterministic checks succeeded.",
        )
        self.assertIsNotNone(pdf_bytes)
        assert pdf_bytes is not None
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_charts_and_edge_cases(self) -> None:
        p = build_default_demo_portfolio()
        analytics = analyze_portfolio(p)
        series = compute_portfolio_historical_series(p)
        pf = run_company_proforma("IREN")
        dcf = calculate_fcff_dcf(pf)
        sens = run_dcf_sensitivity("IREN")
        impact = simulate_trade(p, action="BUY", ticker="AAPL", amount=25_000.0, amount_mode="dollars", funding_source="CASH")
        scen = ScenarioDefinition(scenario_id="S1", label="Test Shock", target_ticker="IREN", gross_margin_override=0.60)
        stress = run_corporate_to_portfolio_stress(p, scen)

        self.assertIsNotNone(charts.chart_portfolio_allocation(analytics))
        self.assertIsNotNone(charts.chart_asset_class_allocation(analytics))
        self.assertIsNotNone(charts.chart_weight_vs_risk_contribution(analytics))
        self.assertIsNotNone(charts.chart_historical_performance(series))
        self.assertIsNotNone(charts.chart_correlation_heatmap(analytics))
        self.assertIsNotNone(charts.chart_valuation_comparison("IREN", 20.0, dcf))
        self.assertIsNotNone(charts.chart_projected_fcff("IREN", dcf["schedule"]))
        self.assertIsNotNone(charts.chart_sensitivity_tornado(sens))
        self.assertIsNotNone(charts.chart_before_after_weights(impact.pre_analytics, impact.post_analytics))
        self.assertIsNotNone(charts.chart_stress_impacts(stress))

        cash_only = build_portfolio_from_target_weights(
            portfolio_id="CASH-1",
            name="All Cash",
            total_capital_usd=100_000.0,
            target_weights={"CASH": 1.0},
        )
        cash_an = analyze_portfolio(cash_only)
        self.assertIsNotNone(charts.chart_weight_vs_risk_contribution(cash_an))
        self.assertIsNotNone(charts.chart_correlation_heatmap(cash_an))

    def test_state_staleness_invalidation(self) -> None:
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
            self.assertEqual(len(NAV_SECTIONS), 8)
            p1 = fake_ss["active_portfolio"]
            sig1 = p1.name
            self.assertTrue(bool(sig1))
            from ui.state import get_active_signature

            s1 = get_active_signature()
            fake_ss["ai_results"]["portfolio_analysis"] = _mock_ai_entry(s1, {"beginner_summary": "ok"})
            self.assertFalse(get_slot_staleness("portfolio_analysis"))

            p2 = build_portfolio_from_target_weights(
                portfolio_id="P2",
                name="Updated Mix",
                total_capital_usd=500_000.0,
                target_weights={"SPY": 0.80, "CASH": 0.20},
            )
            set_active_portfolio(p2)
            self.assertTrue(get_slot_staleness("portfolio_analysis"))
            self.assertIsNone(fake_ss["last_trade_impact"])
            self.assertIsNone(fake_ss["last_stress_result"])

    def test_all_eight_pages_render_empty_and_populated(self) -> None:
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
            p = fake_ss["active_portfolio"]
            from ui.state import get_active_signature

            sig = get_active_signature()

            # 1) Render sidebar and all 8 pages in clean empty state
            app.render_sidebar()
            for render_fn in (
                overview.render,
                portfolio_page.render,
                research.render,
                trade_simulator.render,
                risk_center.render,
                assistant.render,
                executive_report.render,
                transparency.render,
            ):
                render_fn()

            # 2) Populate trade, stress, corporate refusal, and all 7 AI slots
            impact = simulate_trade(p, action="BUY", ticker="IREN", amount=25_000.0, amount_mode="dollars", funding_source="CASH")
            fake_ss["last_trade_impact"] = impact
            scen_iren = ScenarioDefinition(scenario_id="SC-IREN", label="IREN Margin Compression", target_ticker="IREN", gross_margin_override=0.58)
            fake_ss["last_stress_scenario"] = scen_iren
            fake_ss["last_stress_result"] = run_corporate_to_portfolio_stress(p, scen_iren)

            fake_ss["ai_results"]["portfolio_analysis"] = _mock_ai_entry(
                sig,
                {
                    "beginner_summary": "Balanced allocation anchored by SPY and IEF.",
                    "professional_analysis": "Controlled issuer exposure.",
                    "key_metrics_explained": {"Volatility": "Driven by SPY and IREN"},
                    "concentration_and_risk_drivers": ["IREN idiosyncratic volatility"],
                    "mandate_assessment": "Compliant across mandatory limits.",
                    "limitations": ["Pooled ETF look-through unavailable."],
                },
            )
            fake_ss["ai_results"]["corporate_research_IREN"] = _mock_ai_entry(
                sig,
                {
                    "business_model_and_drivers": "HPC and bitcoin mining capacity.",
                    "material_risks": [{"risk": "Power cost spike", "section": "Item 1A", "filing_date": "2026-08-27", "evidence_quote": "power pricing curtailment risk"}],
                    "opportunities_and_uncertainties": ["AI cloud demand"],
                    "capex_liquidity_and_competition": "Elevated CapEx cycle.",
                    "valuation_assumption_challenges": ["Sensitivity to WACC"],
                    "proposed_scenarios": [],
                    "fundamental_screens_interpretation": "Fails conservative screens due to high CapEx.",
                    "disclosure_vs_assumption_distinction": "10-K historical facts separated from projections.",
                },
                validated_scenarios=[
                    {
                        "label": "Power Margin Squeeze",
                        "target_ticker": "IREN",
                        "gross_margin_override": 0.60,
                        "revenue_growth_shift_pp": -5.0,
                        "capex_multiplier": 1.1,
                        "dgs10_shift_bps": 50,
                        "equity_market_shock_pct": 0.0,
                        "filing_date": "2026-08-27",
                        "section": "Item 1A",
                        "evidence_quote": "power pricing curtailment risk",
                        "rationale": "Power costs compress gross margin.",
                    }
                ],
            )
            fake_ss["ai_results"]["last_corporate_research"] = fake_ss["ai_results"]["corporate_research_IREN"]
            fake_ss["ai_results"]["trade_analysis"] = _mock_ai_entry(
                sig,
                {
                    "beginner_summary": "Small IREN addition increases growth exposure.",
                    "professional_analysis": "Increases equity weight modestly.",
                    "metric_changes_explained": "Volatility ticks slightly upward.",
                    "corporate_valuation_considerations": "DCF depends heavily on terminal cash flows.",
                    "mandate_and_risk_tradeoff": "Remains compliant.",
                    "is_unconditional_improvement": False,
                },
            )
            fake_ss["ai_results"]["stress_analysis"] = _mock_ai_entry(
                sig,
                {
                    "risk_drivers_summary": "Margin compression lowers DCF intrinsic value.",
                    "corporate_to_portfolio_transmission": "Equity weight times valuation convergence.",
                    "interest_rate_sensitivity": "Fixed income buffers part of equity shock.",
                    "binding_mandate_constraints": "Scenario loss check evaluated cleanly.",
                    "reversal_conditions": "Margin stabilization above 65%.",
                    "beginner_takeaway": "Single-stock stress remains bounded by small weight.",
                },
            )
            fake_ss["ai_results"]["critical_review"] = _mock_ai_entry(
                sig,
                {
                    "identified_contradictions": [
                        {
                            "title": "DCF Upside vs. CapEx Execution",
                            "side_a_evidence": "Modeled terminal value boosts DCF",
                            "side_b_evidence": "High CapEx absorbs near-term cash flow",
                            "resolution_needed": "Monitor contracted HPC cash collections",
                        }
                    ],
                    "thesis_challenges": ["ETF look-through missing"],
                    "mandatory_guardrail_summary": "Cash and issuer checks remain active.",
                    "overall_critical_stance": "Proceed only with explicit stress awareness.",
                },
            )
            fake_ss["ai_results"]["executive_report"] = _mock_ai_entry(
                sig,
                {
                    "beginner_executive_summary": "Portfolio remains compliant with clear equity/reserve split.",
                    "report_markdown": "## 1. Portfolio Snapshot\n- Total Value balanced.\n## 2. Mandate Summary\n- Compliant.",
                    "investment_action_assessment": "Hold baseline mix or proceed cautiously.",
                    "system_readiness_assessment": "READY_WITH_DISCLOSURES",
                    "system_readiness_rationale": "Engine checks clean; ETF look-through disclosed.",
                },
            )
            fake_ss["assistant_history"] = [
                {
                    "question": "Why is CASH at 10%?",
                    "result": _mock_ai_entry(
                        sig,
                        {
                            "direct_answer": "CASH provides a 10% liquidity buffer.",
                            "beginner_explanation": "Cash stabilizes drawdowns and covers obligations.",
                            "cited_tickers": ["CASH", "SPY"],
                            "missing_calculations_or_inputs": "None",
                        },
                    ),
                }
            ]

            for render_fn in (
                overview.render,
                portfolio_page.render,
                research.render,
                trade_simulator.render,
                risk_center.render,
                assistant.render,
                executive_report.render,
                transparency.render,
            ):
                render_fn()

            # 3) Test Research page explicitly across AAPL, JPM (refusal), MSFT (deferred)
            for tkr in ("AAPL", "JPM", "MSFT"):
                fake_ss["res_ticker"] = tkr
                research.render()

            # 4) Test Risk Center rendering on JPM corporate refusal propagation
            scen_jpm = ScenarioDefinition(scenario_id="SC-JPM", label="JPM Bank Test", target_ticker="JPM")
            fake_ss["last_stress_scenario"] = scen_jpm
            fake_ss["last_stress_result"] = run_corporate_to_portfolio_stress(p, scen_jpm)
            self.assertEqual(fake_ss["last_stress_result"]["portfolio_scenario_status"], "UNAVAILABLE")
            risk_center.render()

    def test_human_confirmation_gate_required_for_ai_scenario(self) -> None:
        p = build_default_demo_portfolio()
        proposal = {
            "target_ticker": "IREN",
            "label": "Curtailment Stress",
            "gross_margin_override": 0.62,
            "revenue_growth_shift_pp": -5.0,
            "capex_multiplier": 1.1,
            "dgs10_shift_bps": 50,
            "equity_market_shock_pct": 0.0,
            "filing_date": "2026-08-27",
            "section": "Item 1A",
            "evidence_quote": "power pricing curtailment risk",
            "rationale": "Power squeeze lowers gross margin.",
        }
        with self.assertRaises(PermissionError):
            execute_confirmed_scenario_proposal(p, proposal, human_confirmed=False)


if __name__ == "__main__":
    unittest.main()
