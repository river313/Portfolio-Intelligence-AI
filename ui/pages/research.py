"""
ui/pages/research.py — Corporate Investment Research, DCF Valuation & Human-Confirmed AI Scenario Bridge
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.corporate_analyst import (
    execute_confirmed_scenario_proposal,
    generate_corporate_research,
)
from core.corporate_dcf import (
    COMPANY_PROFILES,
    calculate_fcfe_comparison,
    calculate_fcff_dcf,
    check_dcf_eligibility,
    run_company_proforma,
    run_dcf_sensitivity,
    value_company,
)
from core.market_data import get_actual_unadjusted_prices
from core.sec_fundamentals import (
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.universe import ALL_MARKET_TICKERS, UNIVERSE
from ui.charts import (
    chart_projected_fcff,
    chart_sensitivity_tornado,
    chart_valuation_comparison,
)
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_page_header,
    render_refusal_panel,
)
from ui.formatting import fmt_currency, fmt_millions, fmt_pct
from ui.state import get_slot_staleness


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    prices = get_actual_unadjusted_prices()

    render_page_header(
        "Investment Research",
        "Audited SEC EDGAR 10-K fundamentals, explicit DCF valuation where eligible, and evidence-backed AI 10-K analysis.",
        badges=[("SEC EDGAR Pre-Cutoff Verified", "info")],
    )

    selectable = [t for t in ALL_MARKET_TICKERS if UNIVERSE[t].asset_class == "equity"]
    col_sel, col_info = st.columns([1.0, 2.2])
    with col_sel:
        ticker = st.selectbox(
            "Select Security for Research",
            options=selectable,
            index=selectable.index("IREN") if "IREN" in selectable else 0,
            key="res_ticker",
        )

    meta = UNIVERSE[ticker]
    caps = meta.capabilities
    mkt_price = prices.get(ticker)
    with col_info:
        render_kpi_row(
            [
                {"label": "Security", "value": f"{ticker} — {meta.name}", "sub": f"Sector: {meta.sector}", "tone": "info"},
                {"label": "Market Price (As-Of)", "value": fmt_currency(mkt_price, 2), "sub": "Unadjusted price", "tone": "muted"},
                {
                    "label": "DCF Modeling Status",
                    "value": "SUPPORTED" if caps.dcf_valuation else "REFUSED / UNSUPPORTED",
                    "sub": caps.dcf_status_label,
                    "tone": "pass" if caps.dcf_valuation else "fail",
                },
            ]
        )

    tabs = st.tabs(["Valuation & Sensitivity", "SEC Fundamentals & Value Screens", "AI 10-K Disclosure Analyst"])

    # --- TAB 1: DCF Valuation ---
    with tabs[0]:
        refusal = check_dcf_eligibility(ticker)
        if refusal:
            render_refusal_panel(
                f"DCF Valuation Unavailable for {ticker}",
                refusal,
                detail=caps.limitation_note,
            )
        else:
            profile = COMPANY_PROFILES[ticker]
            base_a = profile["base_assumptions"]
            st.markdown("#### Interactive Valuation Assumptions")
            a1, a2, a3, a4 = st.columns(4)
            with a1:
                gm_ovr = st.number_input(
                    "Gross Margin (%)",
                    5.0,
                    95.0,
                    float(round(base_a["gross_margin"] * 100.0, 2)),
                    0.5,
                    key=f"res_gm_{ticker}",
                )
            with a2:
                rev_shift = st.number_input("Revenue Growth Shift (pp)", -30.0, 30.0, 0.0, 1.0, key=f"res_rev_{ticker}")
            with a3:
                capex_mult = st.number_input("CapEx Multiplier (x)", 0.5, 3.0, float(base_a.get("capex_multiplier", 1.0)), 0.05, key=f"res_capex_{ticker}")
            with a4:
                wacc_ovr = st.number_input(
                    "WACC (%)",
                    3.0,
                    25.0,
                    float(round(base_a["wacc"] * 100.0, 2)),
                    0.25,
                    key=f"res_wacc_{ticker}",
                )

            custom_assump = {
                "gross_margin": gm_ovr / 100.0,
                "revenue_growth_shift": rev_shift,
                "capex_multiplier": capex_mult,
            }
            try:
                pf = run_company_proforma(ticker, custom_assumptions=custom_assump)
                dcf = calculate_fcff_dcf(pf, wacc=wacc_ovr / 100.0)
                fcfe = calculate_fcfe_comparison(pf)
                val_res = value_company(ticker, custom_assumptions=custom_assump, market_price=mkt_price)
                sens = run_dcf_sensitivity(ticker)
            except ValueError as exc:
                render_refusal_panel(
                    f"Valuation Refused Under Custom Assumptions for {ticker}",
                    str(exc),
                    detail="Adjust gross margin, growth, CapEx, or WACC to satisfy balance-sheet articulation and WACC > g constraints.",
                )
            else:
                upside_pct = ((dcf["value_per_share"] / mkt_price) - 1.0) * 100.0 if mkt_price and mkt_price > 0 else None
                render_kpi_row(
                    [
                        {"label": "FCFF Intrinsic Value", "value": fmt_currency(dcf["value_per_share"], 2), "sub": f"WACC {dcf['wacc']*100:.2f}% | g {dcf['terminal_growth']*100:.2f}%", "tone": "info"},
                        {"label": "Intrinsic Gap vs. Price", "value": fmt_pct(upside_pct, signed=True), "sub": "Intrinsic gap (NOT 1-yr return)", "tone": "pass" if (upside_pct or 0) >= 0 else "fail"},
                        {"label": "Enterprise Value", "value": fmt_millions(dcf["enterprise_value"]), "sub": f"TV Share of EV: {dcf['tv_share_ev']*100:.1f}%", "tone": "warn" if dcf["tv_dependence_flag"] else "muted"},
                        {"label": "FCFE Reference Value", "value": fmt_currency(fcfe["value_per_share"], 2), "sub": f"Base Equity Value: {fmt_millions(dcf['equity_value'])}", "tone": "muted"},
                    ]
                )

                max_gap = max((abs(c["gap"]) for c in pf.get("checks", [])), default=0.0)
                if max_gap > 0.01:
                    st.error(f"Balance sheet check warning: max accounting gap = {max_gap:.3f}M.")
                if dcf["tv_dependence_flag"]:
                    st.warning(dcf["tv_dependence_note"])

                c1, c2 = st.columns(2)
                with c1:
                    if mkt_price:
                        st.plotly_chart(chart_valuation_comparison(ticker, mkt_price, dcf), use_container_width=True)
                with c2:
                    st.plotly_chart(chart_projected_fcff(ticker, dcf["schedule"]), use_container_width=True)

                st.plotly_chart(chart_sensitivity_tornado(sens), use_container_width=True)
                if val_res.refusal_reason:
                    st.warning(val_res.refusal_reason)

    # --- TAB 2: Audited SEC Fundamentals & Legend Screens ---
    with tabs[1]:
        if not caps.legend_screening:
            render_refusal_panel(
                f"Corporate SEC 10-K Fundamentals Unavailable for {ticker}",
                caps.limitation_note or "Pooled index/ETF holdings do not publish single-issuer SEC 10-K company financial statements.",
            )
        else:
            fin = extract_company_financials(ticker, market_price=mkt_price)
            st.caption(
                f"Latest Filing: {fin.latest_filing_form} filed {fin.latest_filing_date} | "
                f"Fiscal Year End: {fin.latest_fiscal_year_end} | Accounting Standard: {fin.accounting_standard}"
            )

            def _fmt_sec_val(v: object) -> str:
                if isinstance(v, (int, float)):
                    return fmt_millions(float(v) / 1e6, 1)
                return str(v) if v is not None else "not found"

            display_rows = []
            for r in fin.rows:
                roe_v = r.get("roe")
                cr_v = r.get("current_ratio")
                display_rows.append(
                    {
                        "FY End": r.get("fiscal_year_end", ""),
                        "Filed": r.get("filed_date", ""),
                        "Revenue": _fmt_sec_val(r.get("revenue")),
                        "Operating Income": _fmt_sec_val(r.get("operating_income")),
                        "Net Income": _fmt_sec_val(r.get("net_income")),
                        "Operating CF": _fmt_sec_val(r.get("operating_cash_flow")),
                        "CapEx": _fmt_sec_val(r.get("capex")),
                        "Total Debt": _fmt_sec_val(r.get("total_debt")),
                        "Cash": _fmt_sec_val(r.get("cash")),
                        "Equity": _fmt_sec_val(r.get("equity")),
                        "ROE": f"{roe_v*100:.1f}%" if isinstance(roe_v, (int, float)) else str(roe_v),
                        "Current Ratio": f"{cr_v:.2f}x" if isinstance(cr_v, (int, float)) else str(cr_v),
                    }
                )
            if display_rows:
                st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)

            st.subheader("Fundamental Value Screens (Buffett / Graham / Burry)")
            s1, s2, s3 = st.columns(3)
            for col, title_s, res in [
                (s1, "Buffett Quality Screen", evaluate_buffett_checks(fin.rows)),
                (s2, "Graham Margin of Safety", evaluate_graham_checks(fin.rows)),
                (s3, "Burry Cash Conversion & Leverage", evaluate_burry_checks(fin.rows)),
            ]:
                with col:
                    verdict = res.get("verdict", "UNKNOWN")
                    passed_c = res.get("passed_count", 0)
                    total_c = res.get("total_checks", 3)
                    st.markdown(f"**{title_s}** (`{verdict}` — {passed_c}/{total_c})")
                    for ck_key in ("check1", "check2", "check3"):
                        chk = res.get(ck_key)
                        if not chk:
                            continue
                        status = chk.get("status", "UNKNOWN")
                        st.markdown(f"- **[{status}]** {chk.get('name')}: {chk.get('details')}")

    # --- TAB 3: AI Corporate Disclosure Analyst + Human-Confirmed Scenario Bridge ---
    with tabs[2]:
        if not caps.ai_disclosure_review:
            render_refusal_panel(
                f"Corporate 10-K AI Review Unavailable for {ticker}",
                caps.limitation_note or "No verified 10-K filing snapshot stored for this security.",
            )
            return

        btn_disabled = bool(st.session_state.get("ai_in_flight", False))
        slot_key = f"corporate_research_{ticker}"
        if st.button(f"Analyze {ticker} 10-K Disclosures & Propose Scenarios", type="primary", key=f"res_ai_btn_{ticker}", disabled=btn_disabled):
            st.session_state["ai_in_flight"] = True
            try:
                with st.spinner(f"Reviewing verified {ticker} 10-K disclosures and generating grounded scenario candidates..."):
                    res = generate_corporate_research(ticker, portfolio=portfolio)
                    st.session_state["ai_results"][slot_key] = res
                    st.session_state["ai_results"]["last_corporate_research"] = res
            finally:
                st.session_state["ai_in_flight"] = False

        cr = st.session_state["ai_results"].get(slot_key)
        if not cr:
            render_empty_state(
                f"No AI Disclosure Review Run for {ticker}",
                "Click the button above to analyze 10-K Risk Factors & MD&A excerpts with grounded citations and structured scenario proposals.",
            )
            return

        render_ai_status_header(cr, is_stale=get_slot_staleness(slot_key))
        parsed = cr["envelope"].parsed_json if cr.get("envelope") else None
        if not parsed:
            render_manual_protocol_fallback(cr, slot_key)
            return

        st.markdown("**Business Model & Core Cash Drivers**")
        st.write(parsed.get("business_model_and_drivers", ""))

        r1, r2 = st.columns(2)
        with r1:
            st.markdown("**Material 10-K Risk Disclosures**")
            for item in parsed.get("material_risks", []):
                if isinstance(item, dict):
                    st.markdown(f"- **{item.get('risk', 'Risk')}** ({item.get('section', '')}, {item.get('filing_date', '')})")
                    if item.get("evidence_quote"):
                        st.caption(f"Evidence: \"{item['evidence_quote']}\"")
                else:
                    st.markdown(f"- {item}")
        with r2:
            st.markdown("**Opportunities & Valuation Assumption Challenges**")
            for item in parsed.get("opportunities_and_uncertainties", []):
                st.markdown(f"- {item}")
            for ch in parsed.get("valuation_assumption_challenges", []):
                st.markdown(f"- *Challenge:* {ch}")

        st.markdown("**CapEx, Liquidity & Competitive Positioning**")
        st.write(parsed.get("capex_liquidity_and_competition", ""))
        st.markdown("**Disclosed Facts vs. Modeling Assumptions**")
        st.write(parsed.get("disclosure_vs_assumption_distinction", ""))

        st.divider()
        st.subheader("Validated AI Scenario Proposals (Human Confirmation Gate)")
        st.caption("Mandatory Policy: AI cannot modify deterministic stress calculations until a human reviews and explicitly confirms the parameters.")

        val_scenarios = cr["validation"].validated_scenarios
        raw_disc = cr.get("context", {}).get("_raw_disclosures_for_validator", {})
        if not val_scenarios:
            st.info("No scenario proposals passed all evidence-quote, filing-date, and DCF-eligibility checks.")
        else:
            for idx, prop in enumerate(val_scenarios):
                with st.container(border=True):
                    st.markdown(f"**Proposal {idx + 1}: {prop.get('label', 'Scenario')}** — `{prop.get('target_ticker')}`")
                    st.write(prop.get("rationale", ""))
                    st.caption(
                        f"Evidence ({prop.get('section')}, {prop.get('filing_date')}): \"{prop.get('evidence_quote', '')}\""
                    )
                    p_cols = st.columns(5)
                    p_cols[0].metric("Gross Margin Override", fmt_pct(prop.get("gross_margin_override"), already_pct=False) if prop.get("gross_margin_override") is not None else "Base")
                    p_cols[1].metric("Rev Growth Shift", f"{float(prop.get('revenue_growth_shift_pp') or 0.0):+.1f} pp")
                    p_cols[2].metric("CapEx Multiplier", f"{float(prop.get('capex_multiplier') or 1.0):.2f}x")
                    p_cols[3].metric("10Y Yield Shock", f"{int(prop.get('dgs10_shift_bps') or 0):+d} bps")
                    p_cols[4].metric("Equity Market Shock", f"{float(prop.get('equity_market_shock_pct') or 0.0) * 100.0:+.1f}%")

                    confirm = st.checkbox(
                        f"I confirm executing Scenario Proposal {idx + 1} in deterministic DCF & portfolio stress engines",
                        key=f"confirm_scen_{ticker}_{idx}",
                    )
                    if st.button(
                        f"Run Confirmed Scenario {idx + 1} in Risk Center",
                        key=f"exec_scen_{ticker}_{idx}",
                        disabled=not confirm,
                    ):
                        executed = execute_confirmed_scenario_proposal(
                            portfolio=portfolio,
                            proposal=prop,
                            human_confirmed=True,
                            raw_item_1a=raw_disc.get("item_1a", ""),
                            raw_item_7=raw_disc.get("item_7", ""),
                        )
                        st.session_state["last_stress_scenario"] = executed["scenario_definition"]
                        st.session_state["last_stress_result"] = executed["stress_result"]
                        st.success(
                            f"Confirmed scenario executed: portfolio impact = "
                            f"{fmt_currency(executed['stress_result']['portfolio_dollar_impact'], 0, signed=True)} "
                            f"({fmt_pct(executed['stress_result']['portfolio_pct_impact'], signed=True)}). "
                            "Full stress breakdown is ready in the Risk Center."
                        )
