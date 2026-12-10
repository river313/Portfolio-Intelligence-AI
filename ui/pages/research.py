"""
ui/pages/research.py — Guided Corporate Investment Research, DCF Valuation & Scenario Bridge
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
from ui.analysis_flows import (
    render_guided_configuration_panel,
    render_progress_status_panel,
)
from ui.charts import (
    chart_projected_fcff,
    chart_sensitivity_tornado,
    chart_valuation_comparison,
)
from ui.components import (
    render_ai_status_header,
    render_empty_state,
    render_eyebrow_header,
    render_kpi_row,
    render_manual_protocol_fallback,
    render_refusal_panel,
    render_safe_md,
)
from ui.formatting import fmt_currency, fmt_millions, fmt_pct


def render() -> None:
    portfolio = st.session_state["active_portfolio"]
    prices = get_actual_unadjusted_prices()

    render_eyebrow_header(
        "Equity & Corporate Intelligence",
        "Investment Research",
        "Customize corporate research scope, review intrinsic DCF valuation where supported, and connect verified 10-K risks to portfolio scenarios.",
        badges=[("SEC EDGAR Pre-Cutoff Verified", "info")],
    )

    selectable = [t for t in ALL_MARKET_TICKERS if UNIVERSE[t].asset_class == "equity"]
    if st.session_state.get("res_ticker") not in selectable:
        st.session_state["res_ticker"] = "IREN" if "IREN" in selectable else selectable[0]

    col_sel, col_info = st.columns([1.0, 2.4])
    with col_sel:
        ticker = st.selectbox(
            "Select Company",
            options=selectable,
            format_func=lambda t: f"{t} — {UNIVERSE[t].name}",
            key="res_ticker",
        )

    meta = UNIVERSE[ticker]
    caps = meta.capabilities
    mkt_price = prices.get(ticker)
    held_w = portfolio.weights_by_ticker().get(ticker, 0.0) * 100.0
    with col_info:
        render_kpi_row(
            [
                {"label": "Security", "value": f"{ticker}", "sub": f"{meta.name} | Portfolio Weight {held_w:.2f}%", "tone": "info"},
                {"label": "Market Price (As-Of)", "value": fmt_currency(mkt_price, 2), "sub": f"Sector: {meta.sector}", "tone": "muted"},
                {
                    "label": "DCF Modeling Scope",
                    "value": "SUPPORTED" if caps.dcf_valuation else "REFUSED / UNAVAILABLE",
                    "sub": caps.dcf_status_label,
                    "tone": "pass" if caps.dcf_valuation else "fail",
                },
            ]
        )

    # Dynamic Guided Research Scope Panel
    with st.expander("Customize Corporate Research Checklist", expanded=False):
        cfg_corp = render_guided_configuration_panel("corporate_research", prefix=f"res_gc_{ticker}", target_ticker=ticker, show_preferences=False)
    # Default all available areas cleanly when collapsed
    selected_corp_areas = set(cfg_corp["selected_areas"])

    # --- 1. Intrinsic Valuation Section ---
    if "Intrinsic valuation" in selected_corp_areas or "Operating drivers" in selected_corp_areas:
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
            gm_val = float(st.session_state.get(f"res_gm_{ticker}", round(base_a["gross_margin"] * 100.0, 2)))
            rev_shift = float(st.session_state.get(f"res_rev_{ticker}", 0.0))
            capex_mult = float(st.session_state.get(f"res_capex_{ticker}", float(base_a.get("capex_multiplier", 1.0))))
            wacc_val = float(st.session_state.get(f"res_wacc_{ticker}", round(base_a["wacc"] * 100.0, 2)))

            with st.expander("Advanced DCF Assumptions & Modeling Controls", expanded=False):
                a1, a2, a3, a4 = st.columns(4)
                with a1:
                    gm_val = st.number_input("Gross Margin (%)", 5.0, 95.0, gm_val, 0.5, key=f"res_gm_{ticker}")
                with a2:
                    rev_shift = st.number_input("Revenue Growth Shift (pp)", -30.0, 30.0, rev_shift, 1.0, key=f"res_rev_{ticker}")
                with a3:
                    capex_mult = st.number_input("CapEx Multiplier (x)", 0.5, 3.0, capex_mult, 0.05, key=f"res_capex_{ticker}")
                with a4:
                    wacc_val = st.number_input("WACC (%)", 3.0, 25.0, wacc_val, 0.25, key=f"res_wacc_{ticker}")
                st.caption(f"Opening profile source: {profile.get('filing_source', 'Audited 10-K')}")

            custom_assump = {
                "gross_margin": gm_val / 100.0,
                "revenue_growth_shift": float(rev_shift) / 100.0,
                "capex_multiplier": capex_mult,
            }
            try:
                pf = run_company_proforma(ticker, custom_assumptions=custom_assump)
                dcf = calculate_fcff_dcf(pf, wacc=wacc_val / 100.0)
                fcfe = calculate_fcfe_comparison(pf)
                val_res = value_company(ticker, custom_assumptions=custom_assump, market_price=mkt_price)
                sens = run_dcf_sensitivity(ticker)
            except ValueError as exc:
                render_refusal_panel(
                    f"Valuation Refused Under Selected Assumptions ({ticker})",
                    str(exc),
                    detail="Adjust margin, growth, CapEx, or WACC in Advanced DCF Assumptions above.",
                )
            else:
                upside_pct = ((dcf["value_per_share"] / mkt_price) - 1.0) * 100.0 if mkt_price and mkt_price > 0 else None
                render_kpi_row(
                    [
                        {"label": "FCFF Intrinsic Value", "value": fmt_currency(dcf["value_per_share"], 2), "sub": f"WACC {dcf['wacc']*100:.2f}% | g {dcf['terminal_growth']*100:.2f}%", "tone": "info"},
                        {"label": "Intrinsic Gap vs. Price", "value": fmt_pct(upside_pct, signed=True), "sub": "Intrinsic gap (NOT 1-yr return)", "tone": "pass" if (upside_pct or 0) >= 0 else "fail"},
                        {"label": "Enterprise Value", "value": fmt_millions(dcf["enterprise_value"]), "sub": f"TV Share of EV: {dcf['tv_share_ev']*100:.1f}%", "tone": "warn" if dcf["tv_dependence_flag"] else "muted"},
                        {"label": "FCFE Reference Value", "value": fmt_currency(fcfe["value_per_share"], 2), "sub": f"Equity Value: {fmt_millions(dcf['equity_value'])}", "tone": "muted"},
                    ]
                )
                if dcf["tv_dependence_flag"]:
                    st.warning(dcf["tv_dependence_note"])
                if val_res.refusal_reason:
                    st.warning(val_res.refusal_reason)

                c1, c2 = st.columns(2)
                with c1:
                    if mkt_price:
                        st.plotly_chart(chart_valuation_comparison(ticker, mkt_price, dcf), use_container_width=True)
                with c2:
                    st.plotly_chart(chart_projected_fcff(ticker, dcf["schedule"]), use_container_width=True)

                if "Valuation sensitivity" in selected_corp_areas:
                    with st.expander("Valuation Sensitivity Tornado & Technical Schedule", expanded=False):
                        st.plotly_chart(chart_sensitivity_tornado(sens), use_container_width=True)

    # --- 2. AI Corporate Disclosure Analyst & Confirmed Scenario Bridge ---
    st.divider()
    st.subheader(f"AI Corporate Disclosure Analyst ({ticker})")
    if not caps.ai_disclosure_review:
        render_refusal_panel(
            f"Corporate 10-K AI Review Unavailable for {ticker}",
            caps.limitation_note or "No verified 10-K filing excerpt is registered for this security.",
        )
    else:
        btn_disabled = bool(st.session_state.get("ai_in_flight", False))
        slot_key = f"corporate_research_{ticker}"
        if st.button(f"Generate Corporate Research ({ticker})", type="primary", key=f"res_ai_btn_{ticker}", disabled=btn_disabled):
            steps = [
                {"label": f"Load Verified {ticker} 10-K Excerpts (Pre-Cutoff)", "status": "Completed", "detail": "SEC filing snapshot ready"},
                {"label": f"Evaluate Fundamental Value Screens & DCF Scope", "status": "Completed" if caps.dcf_valuation else "Unavailable", "detail": caps.dcf_status_label},
                {"label": f"AI 10-K Risk & Scenario Extraction", "status": "Running", "detail": ""},
            ]
            st.session_state["ai_in_flight"] = True
            try:
                with st.status(f"Analyzing {ticker} 10-K Disclosures & Proposals...", expanded=True) as res_status:
                    prog_slot = st.empty()
                    with prog_slot.container():
                        render_progress_status_panel(steps)
                    res = generate_corporate_research(ticker, portfolio=portfolio)
                    st.session_state["ai_results"][slot_key] = res
                    st.session_state["ai_results"]["last_corporate_research"] = res
                    if res["envelope"].response_mode == "UNAVAILABLE":
                        steps[2]["status"] = "Unavailable"
                        steps[2]["detail"] = res["envelope"].error_message or "API unavailable"
                        res_status.update(label="Corporate Research Unavailable (API Error)", state="error", expanded=True)
                    elif res["validation"].is_valid:
                        steps[2]["status"] = "Completed"
                        steps[2]["detail"] = f"{res['envelope'].response_mode} | VALID ({len(res['validation'].validated_scenarios)} scenario proposals)"
                        res_status.update(label=f"{ticker} Corporate Research Complete", state="complete", expanded=False)
                    else:
                        steps[2]["status"] = "Failed"
                        steps[2]["detail"] = "; ".join(res["validation"].errors)
                        res_status.update(label="Corporate Research Flagged by Grounding Validator", state="error", expanded=True)
                    with prog_slot.container():
                        render_progress_status_panel(steps)
                    st.session_state[f"res_steps_{ticker}"] = steps
            except Exception as exc:
                st.error(f"Corporate research error: {exc}")
            finally:
                st.session_state["ai_in_flight"] = False

        if st.session_state.get(f"res_steps_{ticker}"):
            render_progress_status_panel(st.session_state[f"res_steps_{ticker}"])

        cr = st.session_state["ai_results"].get(slot_key)
        if not cr:
            render_empty_state(
                f"Ready to Analyze {ticker} SEC 10-K Disclosures",
                "Click 'Generate Corporate Research' above to extract cited risks, assumption challenges, and human-confirmed stress scenarios.",
            )
        else:
            render_ai_status_header(cr, is_stale=False)
            audit = cr.get("corrective_audit") or {}
            if audit.get("attempted"):
                st.caption(f"Bounded corrective validation retry (1/1): initial={audit.get('initial_errors')} -> final={audit.get('final_status')}.")
            parsed = cr["envelope"].parsed_json if cr.get("envelope") else None
            if not parsed:
                render_manual_protocol_fallback(cr, slot_key)
            else:
                b1, b2 = st.columns(2)
                with b1:
                    with st.container(border=True):
                        st.markdown("**Business Model & Operating Drivers**")
                        render_safe_md(parsed.get("business_model_and_drivers", ""))
                with b2:
                    with st.container(border=True):
                        st.markdown("**Material 10-K Risk Disclosures**")
                        for item in parsed.get("material_risks", []):
                            if isinstance(item, dict):
                                render_safe_md(f"- **{item.get('risk', 'Risk')}** ({item.get('section', '')}, {item.get('filing_date', '')})")
                                if item.get("evidence_quote"):
                                    st.caption(f"Evidence: \"{item['evidence_quote']}\"")
                            else:
                                render_safe_md(f"- {item}")

                with st.expander("Detailed Assumption Challenges, Liquidity & Facts vs. Assumptions", expanded=False):
                    render_safe_md(f"**CapEx, Liquidity & Competition:** {parsed.get('capex_liquidity_and_competition', '')}")
                    render_safe_md(f"**Facts vs. Assumptions:** {parsed.get('disclosure_vs_assumption_distinction', '')}")
                    for ch in parsed.get("valuation_assumption_challenges", []):
                        render_safe_md(f"- *Challenge:* {ch}")

                st.markdown("#### Validated AI Scenario Proposals (Human Confirmation Required)")
                val_scenarios = cr["validation"].validated_scenarios
                raw_disc = cr.get("context", {}).get("_raw_disclosures_for_validator", {})
                if not val_scenarios:
                    st.info("No scenario proposals passed all citation, filing-date, override, and DCF-eligibility checks.")
                else:
                    for idx, prop in enumerate(val_scenarios):
                        with st.container(border=True):
                            render_safe_md(f"**Proposal {idx + 1}: {prop.get('label', 'Scenario')}** — `{prop.get('target_ticker')}`")
                            render_safe_md(prop.get("rationale", ""))
                            st.caption(f"Evidence ({prop.get('section')}, {prop.get('filing_date')}): \"{prop.get('evidence_quote', '')}\"")
                            p_cols = st.columns(5)
                            p_cols[0].metric("Gross Margin", fmt_pct(prop.get("gross_margin_override"), already_pct=False) if prop.get("gross_margin_override") is not None else "Base")
                            p_cols[1].metric("Rev Growth Shift", f"{float(prop.get('revenue_growth_shift_pp') or 0.0):+.2f}")
                            p_cols[2].metric("CapEx Mult", f"{float(prop.get('capex_multiplier') or 1.0):.2f}x")
                            p_cols[3].metric("10Y Yield Shock", f"{int(prop.get('dgs10_shift_bps') or 0):+d} bps")
                            p_cols[4].metric("Equity Shock", f"{float(prop.get('equity_market_shock_pct') or 0.0) * 100.0:+.1f}%")

                            confirm = st.checkbox(
                                f"I confirm executing Scenario Proposal {idx + 1} in deterministic stress engines",
                                key=f"confirm_scen_{ticker}_{idx}",
                            )
                            if st.button(
                                f"Run Confirmed Scenario {idx + 1} in Decision Lab",
                                key=f"exec_scen_{ticker}_{idx}",
                                type="primary",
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
                                st.session_state["decision_lab_workflow"] = "Stress-test my portfolio"
                                pct_out = executed["stress_result"].get("portfolio_pct_impact")
                                if pct_out is None:
                                    st.warning("Scenario executed and propagated corporate refusal as UNAVAILABLE into Decision Lab.")
                                else:
                                    st.success(
                                        f"Confirmed scenario executed: portfolio impact = "
                                        f"{fmt_currency(executed['stress_result']['portfolio_dollar_impact'], 0, signed=True)} "
                                        f"({fmt_pct(pct_out, signed=True)}). Open Decision Lab -> Stress-Test My Portfolio."
                                    )

    # --- 3. Audited SEC 10-K History & Value Screens (Expandable) ---
    if "Company financial performance" in selected_corp_areas:
        with st.expander(f"Audited SEC EDGAR 10-K Financials & Value Screens ({ticker})", expanded=False):
            if not caps.legend_screening:
                st.info(caps.limitation_note or "Pooled securities do not report single-issuer 10-K filings.")
            else:
                fin = extract_company_financials(ticker, market_price=mkt_price)
                st.caption(
                    f"Latest Filing: {fin.latest_filing_form} filed {fin.latest_filing_date} | FY End: {fin.latest_fiscal_year_end}"
                )

                def _fmt_sec_val(v: object) -> str:
                    if isinstance(v, (int, float)):
                        return fmt_millions(float(v) / 1e6, 1)
                    return str(v) if v is not None else "not found"

                display_rows = [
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
                        "ROE": f"{r['roe']*100:.1f}%" if isinstance(r.get("roe"), (int, float)) else str(r.get("roe")),
                        "Current Ratio": f"{r['current_ratio']:.2f}x" if isinstance(r.get("current_ratio"), (int, float)) else str(r.get("current_ratio")),
                    }
                    for r in fin.rows
                ]
                if display_rows:
                    st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)

                s1, s2, s3 = st.columns(3)
                for col, title_s, res in [
                    (s1, "Buffett Screen", evaluate_buffett_checks(fin.rows)),
                    (s2, "Graham Screen", evaluate_graham_checks(fin.rows)),
                    (s3, "Burry Screen", evaluate_burry_checks(fin.rows)),
                ]:
                    with col:
                        st.markdown(f"**{title_s}** (`{res.get('verdict', 'N/A')}` — {res.get('passed_count', 0)}/{res.get('total_checks', 3)})")
                        for ck_key in ("check1", "check2", "check3"):
                            chk = res.get(ck_key)
                            if chk:
                                render_safe_md(f"- **[{chk.get('status', '')}]** {chk.get('name')}: {chk.get('details')}")
