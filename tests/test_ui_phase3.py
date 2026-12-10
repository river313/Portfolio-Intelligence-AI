"""
tests/test_ui_phase3.py — Verification & Regression Suite for Phase 3B AI-First Application
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st

import app
from ai.client import AIResponseEnvelope
from ai.corporate_analyst import execute_confirmed_scenario_proposal, generate_corporate_research
from ai.output_validator import ValidationReport
from ai.portfolio_analyst import answer_portfolio_question
from ai.report_generator import generate_executive_report
from ai.workflow_router import detect_analytical_workflow_route, parse_trade_workflow_intent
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
from ui.analysis_flows import (
    execute_portfolio_guided_analysis,
    get_checklist_options,
    render_progress_status_panel,
)
from ui.briefing import _build_prioritized_considerations, render_portfolio_briefing
from ui.formatting import (
    build_executive_report_pdf,
    build_full_markdown_export,
    escape_markdown_dollars,
    fmt_bps,
    fmt_currency,
    fmt_millions,
    fmt_pct,
    fmt_pp,
    fmt_ratio,
    fmt_shares,
    normalize_report_headings_md,
)
from ui.pages import (
    ai_workspace,
    decision_lab,
    methodology,
    portfolio as portfolio_page,
    reports,
    research,
    settings,
)
from ui.state import (
    NAV_SECTIONS,
    PRIMARY_NAV_SECTIONS,
    SECONDARY_NAV_SECTIONS,
    build_default_demo_portfolio,
    ensure_session_state,
    get_active_signature,
    get_slot_staleness,
    is_guided_bundle_stale,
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
    def test_theme_config_navigation_and_dollar_escaping(self) -> None:
        cfg_path = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"
        self.assertTrue(cfg_path.exists())
        cfg_txt = cfg_path.read_text(encoding="utf-8")
        self.assertIn('base = "dark"', cfg_txt)
        self.assertIn('primaryColor = "#3B82F6"', cfg_txt)

        self.assertEqual(len(PRIMARY_NAV_SECTIONS), 5)
        self.assertEqual(len(SECONDARY_NAV_SECTIONS), 2)
        self.assertEqual(len(NAV_SECTIONS), 7)
        self.assertEqual(PRIMARY_NAV_SECTIONS[0], "AI Workspace")

        sample = "Portfolio is $1,000,000 with expected gain of $85,019 and inline `$HOME` code."
        escaped = escape_markdown_dollars(sample)
        self.assertIn(r"\$1,000,000", escaped)
        self.assertIn(r"\$85,019", escaped)
        self.assertIn("`$HOME`", escaped)

    def test_bounded_nl_workflow_router(self) -> None:
        p = build_default_demo_portfolio()
        r1 = parse_trade_workflow_intent("What happens if I buy $50,000 more of IREN?", p)
        self.assertIsNotNone(r1)
        assert r1 is not None
        self.assertEqual(r1["action"], "INCREASE")
        self.assertEqual(r1["ticker"], "IREN")
        self.assertEqual(r1["amount"], 50_000.0)
        self.assertEqual(r1["amount_mode"], "dollars")
        self.assertIn("funding_source", r1["missing_fields"])

        r2 = parse_trade_workflow_intent("Sell $25,000 of Apple using proceeds", p)
        self.assertIsNotNone(r2)
        assert r2 is not None
        self.assertEqual(r2["action"], "SELL")
        self.assertEqual(r2["ticker"], "AAPL")
        self.assertEqual(r2["amount"], 25_000.0)
        self.assertEqual(r2["missing_fields"], [])

        self.assertIsNone(parse_trade_workflow_intent("Why is my portfolio failing its issuer limit?", p))

        # Comprehensive analytical routing
        self.assertEqual(
            detect_analytical_workflow_route("What happens if I buy $50,000 more of IREN?", p)["route"],
            "TRADE_SIMULATION",
        )
        self.assertEqual(
            detect_analytical_workflow_route("Analyze my portfolio performance, risk, and restrictions", p)["route"],
            "COMPREHENSIVE_PORTFOLIO",
        )
        self.assertEqual(
            detect_analytical_workflow_route("Research IREN valuation and 10-K risks", p)["route"],
            "CORPORATE_RESEARCH",
        )
        self.assertEqual(
            detect_analytical_workflow_route("Understand my risk and stress test losses", p)["route"],
            "RISK_ANALYSIS",
        )
        self.assertEqual(
            detect_analytical_workflow_route("What is my current cash weight?", p)["route"],
            "SIMPLE_QA",
        )

    def test_dynamic_checklists_guided_briefing_and_stale_bundle(self) -> None:
        # Dynamic checklist mandatory locks & capability gating
        cp = get_checklist_options("portfolio_analysis")
        self.assertIn("Investment restrictions", cp["locked_mandatory"])

        ct_iren = get_checklist_options("trade_simulation", target_ticker="IREN")
        self.assertNotIn("Corporate valuation", ct_iren["unavailable_notes"])
        ct_jpm = get_checklist_options("trade_simulation", target_ticker="JPM")
        self.assertIn("Corporate valuation", ct_jpm["unavailable_notes"])

        cc_jpm = get_checklist_options("corporate_research", target_ticker="JPM")
        self.assertIn("Intrinsic valuation", cc_jpm["unavailable_notes"])
        self.assertIn("Valuation sensitivity", cc_jpm["unavailable_notes"])

        cr = get_checklist_options("risk_analysis")
        self.assertIn("Investment mandate compliance", cr["locked_mandatory"])

        # Horizontal risk bar chart verified
        p = build_default_demo_portfolio()
        an = analyze_portfolio(p)
        hfig = charts.chart_weight_vs_risk_contribution(an)
        self.assertTrue(all(tr.orientation == "h" for tr in hfig.data))

        # Guided execution & 9-section visual briefing + stale detection
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
            sig = get_active_signature()
            fake_ss["ai_results"]["portfolio_analysis"] = _mock_ai_entry(
                sig,
                {
                    "beginner_summary": "Portfolio totals $1,000,000.00 with 8.50% net return.",
                    "professional_analysis": "Detailed institutional breakdown.",
                    "key_metrics_explained": {"Sharpe": "0.308 forward Sharpe"},
                    "concentration_and_risk_drivers": ["IREN 5.00% drives 32.42% variance."],
                    "mandate_assessment": "NON-COMPLIANT due to AAPL 10.00% vs 8.00% cap.",
                    "limitations": ["ETF look-through unavailable."],
                },
            )
            bundle = execute_portfolio_guided_analysis(
                portfolio=p,
                selected_areas=cp["areas"],
                preferences={"objective": "Balanced Growth & Income", "horizon": "Medium-Term (3-5 Years)", "risk_tolerance": "Moderate", "depth": "Standard Briefing"},
                force_refresh_ai=False,
            )
            self.assertEqual(len(bundle["execution_steps"]), 5)
            self.assertEqual(bundle["execution_steps"][0]["status"], "Completed")
            self.assertEqual(bundle["execution_steps"][1]["status"], "Completed")
            self.assertEqual(bundle["execution_steps"][4]["status"], "Completed")
            self.assertFalse(is_guided_bundle_stale(bundle))

            render_progress_status_panel(bundle["execution_steps"])
            render_portfolio_briefing(bundle)

            # Verify baseline mandate mappings match exact deterministic outputs (zero None)
            rules_by_id = {r["rule_id"]: r for r in bundle["mandate"]["rules"]}
            self.assertEqual(rules_by_id["M1_FULL_INVESTMENT"]["actual"], "100.00%")
            self.assertEqual(rules_by_id["M1_FULL_INVESTMENT"]["limit"], "100.00%")
            self.assertEqual(rules_by_id["M4_RESERVE_FLOOR"]["actual"], "35.00%")
            self.assertEqual(rules_by_id["M4_RESERVE_FLOOR"]["limit"], ">= 3.00%")
            self.assertEqual(rules_by_id["M5_LIQUIDITY"]["actual"], "100.00%")
            self.assertEqual(rules_by_id["M5_LIQUIDITY"]["limit"], ">= 90.00%")
            self.assertEqual(rules_by_id["M6_DIRECT_ISSUER_CAP"]["actual"], "10.00%")
            self.assertEqual(rules_by_id["M6_DIRECT_ISSUER_CAP"]["limit"], "<= 8.00%")
            self.assertEqual(rules_by_id["O2_RETURN_HURDLE"]["actual"], "8.50%")
            self.assertEqual(rules_by_id["O2_RETURN_HURDLE"]["limit"], ">= 6.50%")
            self.assertEqual(rules_by_id["M7_LOOKTHROUGH_ISSUER"]["category"], "LOOKTHROUGH_AUDIT")

            # Verify considerations respect governance & transaction cost rules
            cons = _build_prioritized_considerations(bundle["analytics"], bundle["mandate"], bundle["valuations"])
            joined_cons = " ".join(
                f"{c.get('finding','')} {c.get('evidence','')} {c.get('consideration','')} {c.get('reversal','')}"
                for c in cons
            )
            self.assertNotIn("None", joined_cons)
            self.assertNotIn("$20,000", joined_cons)
            self.assertIn("authorization", joined_cons.lower())
            self.assertIn("transaction cost", joined_cons.lower())
            self.assertIn("does not automatically resolve", joined_cons.lower())

            # Mutating to a different mandate & portfolio updates dynamic values cleanly and marks bundle STALE
            presets = get_mandate_presets()
            p2 = build_portfolio_from_target_weights(
                "P2",
                "Conservative Test",
                500_000.0,
                {"SPY": 0.50, "IEF": 0.30, "CASH": 0.20},
                constraints=presets["Institutional Conservative Reserve"],
            )
            set_active_portfolio(p2)
            self.assertTrue(is_guided_bundle_stale(bundle))
            b2 = execute_portfolio_guided_analysis(
                portfolio=p2,
                selected_areas=cp["areas"],
                preferences={"objective": "Capital Preservation", "horizon": "Short-Term (1-3 Years)", "risk_tolerance": "Conservative", "depth": "Standard Briefing"},
                force_refresh_ai=False,
            )
            r2_map = {r["rule_id"]: r for r in b2["mandate"]["rules"]}
            self.assertEqual(r2_map["M4_RESERVE_FLOOR"]["actual"], "50.00%")
            self.assertEqual(r2_map["M4_RESERVE_FLOOR"]["limit"], ">= 20.00%")
            self.assertEqual(r2_map["M6_DIRECT_ISSUER_CAP"]["status"], "PASS")

    def test_bounded_corrective_retry_audit(self) -> None:
        p = build_default_demo_portfolio()
        bad_then_good_calls = [0]

        def _ask_transport(url, headers, body, timeout):
            bad_then_good_calls[0] += 1
            if bad_then_good_calls[0] == 1:
                payload = {
                    "direct_answer": "Roughly 80% of the portfolio drives risk.",
                    "beginner_explanation": "About 80% is concentrated.",
                    "cited_tickers": ["SPY"],
                    "missing_calculations_or_inputs": None,
                }
            else:
                payload = {
                    "direct_answer": "Portfolio value is $1,000,000.00 with SPY at 50.00% weight.",
                    "beginner_explanation": "Half of your portfolio is in SPY (50.00%).",
                    "cited_tickers": ["SPY"],
                    "missing_calculations_or_inputs": None,
                }
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        out = answer_portfolio_question(p, "What drives portfolio weight?", transport_fn=_ask_transport)
        self.assertEqual(bad_then_good_calls[0], 2)
        self.assertTrue(out["validation"].is_valid)
        self.assertTrue(out["corrective_audit"]["attempted"])
        self.assertTrue(out["corrective_audit"]["recovered"])
        self.assertTrue(any("80%" in e for e in out["corrective_audit"]["initial_errors"]))

        # Verify retry is strictly bounded at 1 attempt even when still rejected
        corp_calls = [0]

        def _always_bad_corp(url, headers, body, timeout):
            corp_calls[0] += 1
            payload = {
                "business_model_and_drivers": "Data centers.",
                "material_risks": [],
                "opportunities_and_uncertainties": ["Growth"],
                "capex_liquidity_and_competition": "High CapEx.",
                "valuation_assumption_challenges": ["WACC"],
                "proposed_scenarios": [
                    {
                        "label": "Null Scenario",
                        "target_ticker": "IREN",
                        "rationale": "Qualitative only.",
                        "filing_date": "2026-08-27",
                        "section": "Item 1A",
                        "evidence_quote": "power pricing curtailment risk",
                        "gross_margin_override": None,
                        "revenue_growth_shift_pp": None,
                        "capex_multiplier": None,
                        "dgs10_shift_bps": None,
                        "equity_market_shock_pct": None,
                    }
                ],
                "fundamental_screens_interpretation": "Pass/fail screens.",
                "disclosure_vs_assumption_distinction": "Distinct.",
            }
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        corp_out = generate_corporate_research("IREN", portfolio=p, transport_fn=_always_bad_corp)
        self.assertEqual(corp_calls[0], 2)
        self.assertEqual(corp_out["validation"].status, "REJECTED")
        self.assertTrue(corp_out["corrective_audit"]["attempted"])
        self.assertFalse(corp_out["corrective_audit"]["recovered"])

        # Verify Executive Report recovers via bounded retry on unprinted claim & accepts honest negation ("not fully compliant")
        rep_calls = [0]

        def _rep_transport(url, headers, body, timeout):
            rep_calls[0] += 1
            if rep_calls[0] == 1:
                payload = {
                    "beginner_executive_summary": "Portfolio might hit $1,420,000 next year.",
                    "report_markdown": "1. Overview\n8. Portfolio is not fully compliant.\n11. Limitations\n12. Reversal.",
                    "investment_action_assessment": "Review concentration.",
                    "system_readiness_assessment": "REVISE",
                    "system_readiness_rationale": "Concentration cap breached.",
                }
            else:
                payload = {
                    "beginner_executive_summary": "Portfolio totals $1,000,000.00 ($650,000.00 equity); portfolio is not fully compliant due to AAPL exceeding the $80,000.00 cap.",
                    "report_markdown": "1. Overview ($1,000,000.00)\n8. Mandate: Not fully compliant (AAPL 10.00% vs 8.00% / $80,000.00 cap).\n11. Limitations\n12. Reversal.",
                    "investment_action_assessment": "Review AAPL weight vs 8.00% limit.",
                    "system_readiness_assessment": "REVISE",
                    "system_readiness_rationale": "Mandatory issuer limit breached.",
                }
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        rep_out = generate_executive_report(p, transport_fn=_rep_transport)
        self.assertEqual(rep_calls[0], 2)
        self.assertTrue(rep_out["validation"].is_valid, rep_out["validation"].errors)
        self.assertTrue(rep_out["corrective_audit"]["attempted"])
        self.assertTrue(rep_out["corrective_audit"]["recovered"])
        self.assertTrue(any("1,420,000" in e for e in rep_out["corrective_audit"]["initial_errors"]))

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

        with patch("core.portfolio_engine.has_local_price_cache", return_value=False):
            fallback = compute_portfolio_historical_series(p)
            self.assertFalse(fallback["available"])

    def test_formatting_and_pdf_generation(self) -> None:
        self.assertEqual(fmt_currency(1250.5, 2, signed=True), "+$1,250.50")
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
            beginner_summary="Portfolio totals $1,000,000.00 with 8.50% modeled return.",
            markdown_body="## 1. Executive Summary\n- Cash weight is 10.00%.\n| Security | Weight | Value |\n|---|---|---|\n| **SPY** | 50.00% | $500,000.00 |",
            action_assessment="Hold pending review.",
            readiness_assessment="APPROVE",
            readiness_rationale="All deterministic checks succeeded.",
            summary_metrics=[("Total Portfolio Value", "$1,000,000.00"), ("Modeled Net Return", "8.50%")],
            mandate_rows=[{"Restriction": "Direct Issuer Cap", "Category": "Mandatory", "Actual Value": "10.00%", "Required Threshold": "<= 8.00%", "Status": "FAIL"}],
        )
        self.assertIsNotNone(pdf_bytes)
        assert pdf_bytes is not None
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

        # Actually inspect generated PDF contents via pypdf
        import io
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("Executive Portfolio Report", extracted)
        self.assertIn("$1,000,000.00", extracted)
        self.assertIn("Direct Issuer Cap", extracted)
        self.assertIn("<= 8.00%", extracted)
        self.assertIn("Page 1", extracted)

        full_md = build_full_markdown_export(
            title="Executive Portfolio Report — Test",
            subtitle="As-Of Cutoff 2026-12-04",
            meta_lines=["Route: TEST_MOCK"],
            beginner_summary="Summary text.",
            markdown_body="## 1. Executive Summary",
            action_assessment="Conditional review.",
            readiness_assessment="REVISE",
            readiness_rationale="Policy breach.",
            summary_metrics=[("Total Portfolio Value", "$1,000,000.00")],
        )
        self.assertIn("Total Portfolio Value", full_md)
        self.assertIn("#### 1. Executive Summary", normalize_report_headings_md("# Top\n## 1. Executive Summary"))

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

    def test_state_staleness_invalidation(self) -> None:
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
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

    def test_all_seven_sections_render_empty_and_populated(self) -> None:
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
            p = fake_ss["active_portfolio"]
            sig = get_active_signature()

            # 1) Render sidebar and all 5 primary + 2 secondary sections in fresh state
            app.render_sidebar()
            for render_fn in (
                ai_workspace.render,
                portfolio_page.render,
                research.render,
                decision_lab.render,
                reports.render,
                methodology.render,
                settings.render,
            ):
                render_fn()

            # 2) Populate NL trade workflow, simulated trade, stress test, and all 7 AI slots
            fake_ss["pending_workflow_intent"] = parse_trade_workflow_intent("What happens if I buy $50,000 more of IREN?", p)
            impact = simulate_trade(p, action="BUY", ticker="IREN", amount=50_000.0, amount_mode="dollars", funding_source="CASH")
            fake_ss["routed_trade_simulation"] = impact
            fake_ss["last_trade_impact"] = impact
            scen_iren = ScenarioDefinition(scenario_id="SC-IREN", label="IREN Margin Squeeze", target_ticker="IREN", gross_margin_override=0.65)
            fake_ss["last_stress_scenario"] = scen_iren
            fake_ss["last_stress_result"] = run_corporate_to_portfolio_stress(p, scen_iren)

            fake_ss["ai_results"]["portfolio_analysis"] = _mock_ai_entry(
                sig,
                {
                    "beginner_summary": "Portfolio totals $1,000,000 with 8.50% net return.",
                    "professional_analysis": "Controlled equity allocation.",
                    "key_metrics_explained": {"Volatility": "Driven by SPY and IREN"},
                    "concentration_and_risk_drivers": ["IREN 5.00% weight drives 32.42% risk."],
                    "mandate_assessment": "NON-COMPLIANT due to AAPL 10.00% vs 8.00% cap.",
                    "limitations": ["Pooled ETF look-through unavailable."],
                },
            )
            fake_ss["ai_results"]["corporate_research_IREN"] = _mock_ai_entry(
                sig,
                {
                    "business_model_and_drivers": "HPC and bitcoin mining.",
                    "material_risks": [{"risk": "Power cost", "section": "Item 1A", "filing_date": "2026-08-27", "evidence_quote": "power pricing curtailment risk"}],
                    "opportunities_and_uncertainties": ["AI cloud demand"],
                    "capex_liquidity_and_competition": "Elevated CapEx.",
                    "valuation_assumption_challenges": ["WACC sensitivity"],
                    "proposed_scenarios": [],
                    "fundamental_screens_interpretation": "CapEx reduces near-term FCF.",
                    "disclosure_vs_assumption_distinction": "Distinct.",
                },
                validated_scenarios=[
                    {
                        "label": "Power Margin Squeeze",
                        "target_ticker": "IREN",
                        "gross_margin_override": 0.65,
                        "revenue_growth_shift_pp": 0.0,
                        "capex_multiplier": 1.0,
                        "dgs10_shift_bps": 50,
                        "equity_market_shock_pct": 0.0,
                        "filing_date": "2026-08-27",
                        "section": "Item 1A",
                        "evidence_quote": "power pricing curtailment risk",
                        "rationale": "Power squeeze lowers gross margin.",
                    }
                ],
            )
            fake_ss["ai_results"]["last_corporate_research"] = fake_ss["ai_results"]["corporate_research_IREN"]
            fake_ss["ai_results"]["trade_analysis"] = _mock_ai_entry(
                sig,
                {
                    "beginner_summary": "Adding $50,000 of IREN raises volatility.",
                    "professional_analysis": "Marginally increases equity exposure.",
                    "metric_changes_explained": "Cash declines.",
                    "corporate_valuation_considerations": "Terminal value heavy.",
                    "mandate_and_risk_tradeoff": "Check issuer cap.",
                    "is_unconditional_improvement": False,
                },
            )
            fake_ss["ai_results"]["stress_analysis"] = _mock_ai_entry(
                sig,
                {
                    "risk_drivers_summary": "Margin compression lowers DCF value.",
                    "corporate_to_portfolio_transmission": "Equity weight times convergence shock.",
                    "interest_rate_sensitivity": "Fixed income buffers part of shock.",
                    "binding_mandate_constraints": "Mandate rules active.",
                    "reversal_conditions": "Margin stabilization.",
                    "beginner_takeaway": "Single-stock stress stays bounded.",
                },
            )
            fake_ss["ai_results"]["critical_review"] = _mock_ai_entry(
                sig,
                {
                    "identified_contradictions": [
                        {
                            "title": "DCF Upside vs. CapEx",
                            "side_a_evidence": "High CAPM expected return",
                            "side_b_evidence": "Negative intrinsic gap",
                            "resolution_needed": "Verify cash contracts",
                        }
                    ],
                    "thesis_challenges": ["ETF look-through unavailable"],
                    "mandatory_guardrail_summary": "Issuer cap breach active.",
                    "overall_critical_stance": "Proceed with explicit caution.",
                },
            )
            fake_ss["ai_results"]["executive_report"] = _mock_ai_entry(
                sig,
                {
                    "beginner_executive_summary": "Portfolio totals $1,000,000.",
                    "report_markdown": "## 1. Executive Overview\n- Value is $1,000,000.",
                    "investment_action_assessment": "Hold pending review.",
                    "system_readiness_assessment": "REVISE",
                    "system_readiness_rationale": "Issuer breach requires committee attention.",
                },
            )
            fake_ss["assistant_history"] = [
                {
                    "question": "Why is CASH at 10%?",
                    "result": _mock_ai_entry(
                        sig,
                        {
                            "direct_answer": "CASH is $100,000.00 (10.00% liquidity buffer).",
                            "beginner_explanation": "Cash stabilizes drawdowns.",
                            "cited_tickers": ["CASH", "SPY"],
                            "missing_calculations_or_inputs": None,
                        },
                    ),
                }
            ]

            for render_fn in (
                ai_workspace.render,
                portfolio_page.render,
                research.render,
                reports.render,
                methodology.render,
                settings.render,
            ):
                render_fn()

            # Test all 3 workflows in Decision Lab (including JPM refusal propagation)
            for wf in decision_lab.WORKFLOWS:
                fake_ss["decision_lab_workflow"] = wf
                decision_lab.render()

            scen_jpm = ScenarioDefinition(scenario_id="SC-JPM", label="JPM Bank Refusal", target_ticker="JPM")
            fake_ss["last_stress_scenario"] = scen_jpm
            fake_ss["last_stress_result"] = run_corporate_to_portfolio_stress(p, scen_jpm)
            fake_ss["decision_lab_workflow"] = "Stress-test my portfolio"
            decision_lab.render()

            for tkr in ("AAPL", "JPM", "MSFT"):
                fake_ss["res_ticker"] = tkr
                research.render()

    def test_human_confirmation_gate_required_for_ai_scenario(self) -> None:
        p = build_default_demo_portfolio()
        proposal = {
            "target_ticker": "IREN",
            "label": "Curtailment Stress",
            "gross_margin_override": 0.65,
            "revenue_growth_shift_pp": 0.0,
            "capex_multiplier": 1.0,
            "dgs10_shift_bps": 50,
            "equity_market_shock_pct": 0.0,
            "filing_date": "2026-08-27",
            "section": "Item 1A",
            "evidence_quote": "power pricing curtailment risk",
            "rationale": "Power squeeze.",
        }
        with self.assertRaises(PermissionError):
            execute_confirmed_scenario_proposal(p, proposal, human_confirmed=False)

    def test_ui_pp_to_decimal_conversion_and_stress_bounded_retry(self) -> None:
        from ai.risk_analyst import generate_stress_analysis
        from core.portfolio_engine import analyze_portfolio
        from ui.pages import decision_lab

        p = build_default_demo_portfolio()
        an = analyze_portfolio(p)

        # Bare-mode check: Decision Lab Stress UI rev_shift (-5.0 pp) converts to decimal -0.05
        fake_ss = _SessionDict(
            {
                "active_portfolio": p,
                "ai_results": {},
                "ai_in_flight": False,
                "last_trade_impact": None,
                "last_stress_scenario": None,
                "last_stress_result": None,
                "decision_lab_workflow": "Stress-test my portfolio",
                "dl_rc_checklist": ["Volatility", "Stress scenarios", "Risk contribution", "Concentration"],
                "dl_rc_target_tkr": "IREN",
                "dl_rc_label": "Bear PP Unit Test",
                "dl_rc_use_gm": True,
                "dl_rc_gm": 65.0,
                "dl_rc_rev": -5.0,
                "dl_rc_capex": 1.05,
                "dl_rc_bps": 0,
                "dl_rc_eq": 0.0,
                "dl_rc_inc_ai": False,
            }
        )

        def _fake_num(label, *args, **kwargs):
            key = kwargs.get("key", "")
            return fake_ss.get(key, kwargs.get("value", 0.0))

        def _fake_btn(label, *args, **kwargs):
            return kwargs.get("key") == "dl_rc_run_btn"

        with (
            patch("streamlit.session_state", fake_ss),
            patch.object(decision_lab.st, "number_input", side_effect=_fake_num),
            patch.object(decision_lab.st, "button", side_effect=_fake_btn),
            patch.object(decision_lab.st, "selectbox", side_effect=lambda *a, **kw: "IREN"),
            patch.object(decision_lab.st, "text_input", side_effect=lambda *a, **kw: "Bear PP Unit Test"),
            patch.object(decision_lab.st, "checkbox", side_effect=lambda *a, **kw: kw.get("key") == "dl_rc_use_gm"),
        ):
            decision_lab._render_stress_workflow(p, an)

        self.assertIsNotNone(fake_ss["last_stress_scenario"])
        self.assertAlmostEqual(fake_ss["last_stress_scenario"].revenue_growth_shift_pp, -0.05, places=6)
        self.assertTrue(fake_ss["last_stress_result"]["corporate_validation_passed"])
        self.assertAlmostEqual(fake_ss["last_stress_result"]["corporate_shocked_price_floor"], 0.11, places=2)

        # Verify generate_stress_analysis uses bounded 1/1 corrective retry
        scen = fake_ss["last_stress_scenario"]
        s_res = fake_ss["last_stress_result"]
        calls = {"n": 0}
        bad_payload = {
            "risk_drivers_summary": "IREN loss is $40,000 fabricated.",
            "corporate_to_portfolio_transmission": "Test.",
            "interest_rate_sensitivity": "Test.",
            "binding_mandate_constraints": ["M6 FAIL"],
            "reversal_conditions": ["Test."],
            "beginner_takeaway": "Test.",
        }
        good_payload = {
            "risk_drivers_summary": "IREN represents 5.00% of weight and 32.42% of risk.",
            "corporate_to_portfolio_transmission": f"Portfolio impact is ${abs(s_res['portfolio_dollar_impact']):,.2f}.",
            "interest_rate_sensitivity": "DGS10 unchanged.",
            "binding_mandate_constraints": ["AAPL 10.00% > 8.00%"],
            "reversal_conditions": ["Trim AAPL."],
            "beginner_takeaway": "Volatile equities drive losses.",
        }

        def _retry_transport(u, h, b, t):
            calls["n"] += 1
            return {"choices": [{"message": {"content": json.dumps(bad_payload if calls["n"] == 1 else good_payload)}}]}

        out = generate_stress_analysis(p, scen, s_res, transport_fn=_retry_transport)
        self.assertTrue(out["validation"].is_valid)
        self.assertTrue(out["corrective_audit"]["attempted"])
        self.assertTrue(out["corrective_audit"]["recovered"])

    def test_ai_first_nlp_routing_withdrawal_clarification_and_cashflow_validation(self) -> None:
        from ai.portfolio_analyst import analyze_external_headline, explain_cash_flow_impact
        from core.trade_simulator import run_withdrawal_sensitivity_table, simulate_cash_flow
        from ui.pages import research

        p = build_default_demo_portfolio()

        # Ambiguous $250k withdrawal triggers clarification
        r_w = detect_analytical_workflow_route("What happens if I withdraw $250,000?", p)
        self.assertEqual(r_w["route"], "WITHDRAWAL_SIM")
        self.assertTrue(r_w["cashflow_intent"]["clarification_needed"])
        self.assertIn("funding_method", r_w["cashflow_intent"]["missing_fields"])
        self.assertEqual(r_w["cashflow_intent"]["amount"], 250_000.0)

        # Explicit proportional withdrawal clears clarification
        r_wp = detect_analytical_workflow_route("What happens if I withdraw $250,000 proportionally?", p)
        self.assertEqual(r_wp["route"], "WITHDRAWAL_SIM")
        self.assertFalse(r_wp["cashflow_intent"]["clarification_needed"])
        self.assertEqual(r_wp["cashflow_intent"]["funding_method"], "PROPORTIONAL")

        # Contribution, trade, interest rate stress, combined corporate+portfolio, exec report, risk Q&A
        self.assertEqual(detect_analytical_workflow_route("What if I add $100,000?", p)["route"], "CONTRIBUTION_SIM")
        r_tr = detect_analytical_workflow_route("What happens if I sell $50,000 of Apple?", p)
        self.assertEqual(r_tr["route"], "TRADE_SIMULATION")
        self.assertEqual(r_tr["ticker"], "AAPL")
        self.assertEqual(r_tr["trade_intent"]["amount"], 50_000.0)

        r_st = detect_analytical_workflow_route("What happens if interest rates increase by 100 basis points?", p)
        self.assertEqual(r_st["route"], "STRESS_SIM")
        self.assertEqual(r_st["stress_intent"]["dgs10_shift_bps"], 100)

        r_cp = detect_analytical_workflow_route("Analyze IREN's valuation and its impact on my portfolio.", p)
        self.assertEqual(r_cp["route"], "CORPORATE_AND_PORTFOLIO")
        self.assertEqual(r_cp["ticker"], "IREN")

        self.assertEqual(detect_analytical_workflow_route("Why is IREN contributing so much portfolio risk?", p)["route"], "SIMPLE_QA")
        self.assertEqual(detect_analytical_workflow_route("Generate a complete executive portfolio report.", p)["route"], "EXECUTIVE_REPORT")

        # Cash-flow AI explanation validates against engine figures and rejects fabricated numbers
        imp = simulate_cash_flow(p, "WITHDRAWAL", 250_000.0, "PROPORTIONAL")
        sens = run_withdrawal_sensitivity_table(p, (50_000.0, 100_000.0, 250_000.0, 500_000.0), "PROPORTIONAL")

        def _good_cf_transport(u, h, b, t):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "direct_answer": f"External withdrawal of $250,000.00 reduces portfolio value to ${imp.post_analytics['total_value']:,.2f} after ${imp.transaction_cost_usd:,.2f} in transaction costs.",
                                    "beginner_explanation": "Withdrawing money proportionally is an external cash flow, not an investment loss, so percentage weights stay unchanged.",
                                    "cited_tickers": ["SPY", "IEF", "AAPL", "IREN", "CASH"],
                                    "missing_calculations_or_inputs": "",
                                }
                            )
                        }
                    }
                ]
            }

        cf_ai = explain_cash_flow_impact(p, imp, sensitivity_rows=sens, transport_fn=_good_cf_transport)
        self.assertTrue(cf_ai["validation"].is_valid)

        def _bad_hl_transport(u, h, b, t):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "direct_answer": "IREN will hit $999.99 tomorrow.",
                                    "beginner_explanation": "Unverified projection.",
                                    "cited_tickers": ["IREN"],
                                    "missing_calculations_or_inputs": "Headline-based only.",
                                }
                            )
                        }
                    }
                ]
            }

        hl_ai = analyze_external_headline(p, "IREN", "IREN announces power expansion.", transport_fn=_bad_hl_transport)
        self.assertFalse(hl_ai["validation"].is_valid)

        # Bare-mode render of Investment Research on an ETF ("SPY") without crashing
        fake_ss = _SessionDict()
        with patch.object(st, "session_state", fake_ss):
            ensure_session_state()
            fake_ss["research_selected_ticker"] = "SPY"
            with patch("ui.pages.research.st.selectbox", side_effect=lambda label, options, **kw: fake_ss.get(kw.get("key"), options[0])):
                research.render()


if __name__ == "__main__":
    unittest.main()
