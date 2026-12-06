"""Temporary visual verification dashboard for Portfolio Intelligence AI (Phase 2B).

Directly calls deterministic engines in `core/` so financial inputs, intermediate
schedules, formulas, trade simulations, stress bridges, and automated validations can
be inspected transparently before Phase 2C AI work begins.
"""

from __future__ import annotations

import io
import json
import sys
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.corporate_dcf import (
    COMPANY_PROFILES,
    calculate_fcfe_comparison,
    calculate_fcff_dcf,
    check_dcf_eligibility,
    run_company_proforma,
    run_dcf_sensitivity,
    value_company,
)
from core.mandate_engine import evaluate_mandate
from core.market_data import (
    get_actual_unadjusted_prices,
    has_local_price_cache,
    load_common_window_monthly_stats,
    load_pit_macro_value,
    load_price_audit_snapshot,
)
from core.models import MandateConstraints, ScenarioDefinition
from core.portfolio_engine import (
    analyze_portfolio,
    build_portfolio_from_quantities,
    build_portfolio_from_target_weights,
    compute_capm_expected_returns,
)
from core.scenario_bridge import compare_pre_post_trade_stress, run_corporate_to_portfolio_stress
from core.sec_fundamentals import (
    METRIC_DEFINITIONS,
    evaluate_buffett_checks,
    evaluate_burry_checks,
    evaluate_graham_checks,
    extract_company_financials,
)
from core.trade_simulator import simulate_trade
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, SUPPORTED_EQUITIES, UNIVERSE
from tests.fixtures.synthetic_fixture import SYNTHETIC_DCF_PROFILE
from ai.client import get_ai_config, get_rate_limit_status
from ai.context_builder import compute_portfolio_signature
from ai.corporate_analyst import execute_confirmed_scenario_proposal, generate_corporate_research
from ai.portfolio_analyst import answer_portfolio_question, generate_portfolio_analysis, is_analysis_stale
from ai.report_generator import generate_executive_report
from ai.risk_analyst import generate_critical_review, generate_stress_analysis
from ai.trade_analyst import generate_trade_analysis

st.set_page_config(
    page_title="Portfolio Intelligence AI — Dev Verification Dashboard",
    layout="wide",
)

SECTIONS = [
    "1. Data Inspector",
    "2. Corporate Valuation",
    "3. Portfolio Builder",
    "4. Trade Simulator",
    "5. Corporate-to-Portfolio Stress Test",
    "6. Validation Center",
    "7. AI Intelligence Center",
]


def _default_portfolio():
    """Create default balanced portfolio for testing if session state is empty."""
    return build_portfolio_from_target_weights(
        portfolio_id="DEV-TEST-01",
        name="Verification Test Portfolio (Balanced)",
        total_capital_usd=1_000_000.0,
        target_weights={"SPY": 0.50, "IEF": 0.25, "AAPL": 0.10, "IREN": 0.05, "CASH": 0.10},
        constraints=MandateConstraints(),
        as_of_date=COMMON_AS_OF_DATE,
    )


def _ensure_session_state() -> None:
    if "active_portfolio" not in st.session_state:
        st.session_state["active_portfolio"] = _default_portfolio()
    if "last_trade_impact" not in st.session_state:
        st.session_state["last_trade_impact"] = None
    if "last_stress_scenario" not in st.session_state:
        st.session_state["last_stress_scenario"] = None
    if "last_stress_result" not in st.session_state:
        st.session_state["last_stress_result"] = None
    if "ai_results" not in st.session_state:
        st.session_state["ai_results"] = {}


def render_data_inspector() -> None:
    st.header("1. Data Inspector — Verified Sources vs. Modeling Assumptions")
    st.caption(
        f"Common Point-in-Time Analysis Cutoff: {COMMON_AS_OF_DATE} | "
        "Separates verified SEC EDGAR, ALFRED macro, and market price facts from forward assumptions."
    )

    col_a, col_b, col_c = st.columns(3)
    dgs10 = load_pit_macro_value("DGS10", COMMON_AS_OF_DATE)
    fedfunds = load_pit_macro_value("FEDFUNDS", COMMON_AS_OF_DATE)
    cpi = load_pit_macro_value("CPIAUCSL", COMMON_AS_OF_DATE)

    col_a.metric("10Y Treasury (DGS10)", f"{dgs10['value']:.2f}%", f"Obs: {dgs10['observation_date']}")
    col_b.metric("Fed Funds (FEDFUNDS)", f"{fedfunds['value']:.2f}%", f"Obs: {fedfunds['observation_date']}")
    col_c.metric("CPI-U Level (CPIAUCSL)", f"{cpi['value']:.3f}", f"Obs: {cpi['observation_date']}")

    st.subheader("Point-in-Time Macro Series Metadata")
    macro_df = pd.DataFrame([
        {
            "Series ID": "DGS10",
            "Source": "ALFRED / FRED Vintage",
            "Observation Date": dgs10["observation_date"],
            "Vintage Cutoff": dgs10["vintage_cutoff"],
            "Actual Value": f"{dgs10['value']:.2f}%",
            "Engine Usage": f"CAPM risk-free anchor (R_f = {dgs10['value']:.2f}%) and IEF expected yield",
        },
        {
            "Series ID": "FEDFUNDS",
            "Source": "ALFRED / FRED Vintage",
            "Observation Date": fedfunds["observation_date"],
            "Vintage Cutoff": fedfunds["vintage_cutoff"],
            "Actual Value": f"{fedfunds['value']:.2f}%",
            "Engine Usage": f"CASH / BIL expected yield ({fedfunds['value']:.2f}%) and Sharpe excess-return baseline",
        },
        {
            "Series ID": "CPIAUCSL",
            "Source": "ALFRED / FRED Vintage",
            "Observation Date": cpi["observation_date"],
            "Vintage Cutoff": cpi["vintage_cutoff"],
            "Actual Value": f"{cpi['value']:.3f}",
            "Engine Usage": "Macro inflation reference (Index 1982-84=100)",
        },
    ])
    st.dataframe(macro_df, hide_index=True)

    st.subheader("Market Price Methodology Audit (Unadjusted Execution vs. Adjusted Return Prices)")
    audit = load_price_audit_snapshot()
    unadj_prices = get_actual_unadjusted_prices(COMMON_AS_OF_DATE)
    cache_status = "Present (data/cache/prices)" if has_local_price_cache() else "Absent (degrades to snapshot audit)"
    st.info(
        f"Local Daily/Monthly Price Cache: **{cache_status}** | "
        f"Common Daily Window: {audit['common_daily_window']['start']} to {audit['common_daily_window']['end']} | "
        f"Common Monthly Return Window: {audit['common_monthly_window']['first_month_end']} to {audit['common_monthly_window']['last_month_end']} "
        f"({audit['common_monthly_window']['return_months']} monthly returns)"
    )

    price_rows: List[Dict[str, Any]] = []
    for t in ALL_MARKET_TICKERS:
        info = audit["per_ticker_audit"][t]
        hist = audit["historical_summary_common_window"][t]
        price_rows.append({
            "Ticker": t,
            "Asset Class": UNIVERSE[t].asset_class,
            "Actual Unadj Close ($)": unadj_prices[t],
            "Last Adj Close ($)": info["last_adj_close"],
            "First Daily Obs": info["first_date"],
            "Last Daily Obs": info["last_date"],
            "Div Events": info["dividend_events_in_window"],
            "Split Events": info["split_events_in_window"],
            "Hist Ann Return (60m %)": hist["monthly_ann_arith_return_pct"],
            "Hist CAGR (60m %)": hist["monthly_cagr_pct"],
            "Hist Ann Vol (60m %)": hist["monthly_ann_vol_pct"],
        })
    st.dataframe(pd.DataFrame(price_rows), hide_index=True)

    st.subheader("SEC EDGAR XBRL Financial Statement Inspector")
    selected_eq = st.selectbox("Select Equity for SEC Filing Inspection", list(SUPPORTED_EQUITIES))
    cf = extract_company_financials(selected_eq, market_price=unadj_prices[selected_eq])
    st.write(
        f"**{cf.entity_name}** (`CIK {cf.cik}`) | Form `{cf.latest_filing_form}` | "
        f"Filed `{cf.latest_filing_date}` | FY End `{cf.latest_fiscal_year_end}` | Standard `{cf.accounting_standard}`"
    )
    if cf.data_notes:
        for note in cf.data_notes:
            st.warning(note)

    sec_df = pd.DataFrame(cf.rows)
    st.dataframe(sec_df, hide_index=True)

    with st.expander("Verified XBRL Tag Mappings & Metric Definitions"):
        tag_rows = [
            {
                "Metric": k,
                "SEC Tag Used": v,
                "Definition": METRIC_DEFINITIONS.get(k, "Profile / Derived metric"),
            }
            for k, v in cf.source_tags.items()
        ]
        st.dataframe(pd.DataFrame(tag_rows), hide_index=True)

    if selected_eq in COMPANY_PROFILES:
        with st.expander(f"Actual Source Facts vs. Forward Modeling Assumptions — {selected_eq}"):
            prof = COMPANY_PROFILES[selected_eq]
            st.write("**Actual SEC Opening Balance Sheet ($M)** —", prof["filing_source"])
            st.json(prof["opening_bs"])
            st.write("**Forward-Looking Modeling Assumptions (User-Adjustable in Tab 2)**")
            st.json(prof["base_assumptions"])


def render_corporate_valuation() -> None:
    st.header("2. Corporate Valuation — Pro-Forma 3-Statement & FCFF / FCFE Engine")

    ticker = st.selectbox("Select Equity Ticker to Evaluate", list(SUPPORTED_EQUITIES))
    refusal = check_dcf_eligibility(ticker)
    unadj_prices = get_actual_unadjusted_prices(COMMON_AS_OF_DATE)
    mkt_price = unadj_prices[ticker]

    if refusal:
        st.error(refusal)
        val = value_company(ticker, market_price=mkt_price)
        st.json(val.__dict__)
        return

    prof = COMPANY_PROFILES[ticker]
    base_a = prof["base_assumptions"]

    st.subheader(f"Adjustable Forward-Looking Assumptions — {prof['company_name']} ({ticker})")
    st.caption(
        f"Opening financials from {prof['filing_source']} (actual historical data) | "
        f"Actual Market Close ({COMMON_AS_OF_DATE}): **${mkt_price:,.2f}**"
    )

    c1, c2, c3, c4 = st.columns(4)
    rev_shift_pp = c1.slider("Revenue Growth Shift (pp/yr)", -20.0, 20.0, 0.0, 0.5) / 100.0
    gm_override = c2.slider(
        "Gross Margin (%)",
        min_value=20.0,
        max_value=85.0,
        value=round(base_a["gross_margin"] * 100.0, 1),
        step=0.5,
    ) / 100.0
    capex_mult = c3.slider("CapEx Multiplier (x)", 0.50, 2.00, 1.00, 0.05)
    wacc_override = c4.slider(
        "WACC (%)",
        min_value=5.0,
        max_value=20.0,
        value=round(base_a["wacc"] * 100.0, 2),
        step=0.25,
    ) / 100.0

    c5, c6 = st.columns(2)
    tg_override = c5.slider(
        "Terminal Growth Rate (%)",
        min_value=0.0,
        max_value=5.0,
        value=round(base_a["terminal_growth"] * 100.0, 2),
        step=0.25,
    ) / 100.0
    use_unlevered = c6.checkbox("Use Unlevered Taxes on EBIT (standard FCFF)", value=True)

    adjusted_growth = [round(g + rev_shift_pp, 6) for g in base_a["revenue_growth"]]
    custom_assumptions = {
        "revenue_growth": adjusted_growth,
        "gross_margin": gm_override,
        "capex_multiplier": capex_mult,
        "wacc": wacc_override,
        "terminal_growth": tg_override,
    }

    try:
        proforma = run_company_proforma(ticker, custom_assumptions=custom_assumptions)
        dcf = calculate_fcff_dcf(proforma, use_unlevered_tax=use_unlevered)
        fcfe = calculate_fcfe_comparison(proforma)
        base_val = value_company(ticker, custom_assumptions=custom_assumptions, market_price=mkt_price)
    except ValueError as exc:
        st.error(f"Validation / Model Refusal Triggered: {exc}")
        return

    # Transparent CAPM vs Profile WACC comparison
    capm = compute_capm_expected_returns(as_of_date=COMMON_AS_OF_DATE)
    shares_m = proforma["params"]["shares_outstanding"]
    mkt_cap_m = mkt_price * shares_m
    debt_m = proforma["opening_bs"]["term_debt"]
    tot_cap_m = mkt_cap_m + debt_m
    ke_capm = capm["expected_gross_returns"][ticker]
    kd_at = proforma["params"]["pretax_cost_of_debt"] * (1.0 - proforma["params"]["tax_rate_normalized"])
    capm_wacc = (mkt_cap_m / tot_cap_m) * ke_capm + (debt_m / tot_cap_m) * kd_at

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Actual Unadj Price", f"${mkt_price:,.2f}")
    m2.metric("FCFF Intrinsic Value/Sh", f"${dcf['value_per_share']:,.2f}", f"{base_val.dcf_upside_downside_pct:+.2f}% vs mkt")
    m3.metric("Enterprise Value ($M)", f"${dcf['enterprise_value']:,.2f}")
    m4.metric("Equity Value ($M)", f"${dcf['equity_value']:,.2f}")
    m5.metric("TV Share of EV", f"{dcf['tv_share_ev']*100:.1f}%")

    st.info(
        f"**Formulas Used:** `FCFF = EBIT - UnleveredTax + D&A - CapEx - dNWC` | "
        f"`TV_5 = FCFF_5 * (1 + g) / (WACC - g)` | `EV = Sum(PV_FCFF) + PV(TV_5)` | "
        f"`Equity = EV + OpeningCash (${dcf['cash']:,.2f}M) - OpeningDebt (${dcf['debt']:,.2f}M)` | "
        f"`Value/Share = Equity / {shares_m:,.3f}M shares`\n\n"
        f"**WACC Transparency Note:** Active DCF WACC = `{wacc_override*100:.2f}%` (model input). "
        f"For comparison, spot market-weight CAPM WACC using beta `{capm['betas'][ticker]:.2f}` "
        f"(r_e={ke_capm*100:.2f}%, after-tax r_d={kd_at*100:.2f}%, E/(E+D)={mkt_cap_m/tot_cap_m*100:.1f}%) = `{capm_wacc*100:.2f}%`."
    )

    tab_fcff, tab_is_cf, tab_bridge, tab_sens, tab_checks = st.tabs([
        "FCFF Valuation Schedule",
        "Pro-Forma IS / CF / BS Checks",
        "EV-to-Equity & FCFE Bridge",
        "Base-Case Sensitivity Grid",
        "Graham / Buffett / Burry Screens",
    ])

    with tab_fcff:
        st.dataframe(pd.DataFrame(dcf["schedule"]), hide_index=True)

    with tab_is_cf:
        st.write("**Projected Income Statement ($M)**")
        st.dataframe(pd.DataFrame(proforma["is_list"]), hide_index=True)
        st.write("**Projected Cash Flow Statement ($M)**")
        st.dataframe(pd.DataFrame(proforma["cf_list"]), hide_index=True)
        st.write("**3-Statement Balance Sheet & Liquidity Checks ($M)**")
        st.dataframe(pd.DataFrame(proforma["checks"]), hide_index=True)

    with tab_bridge:
        bridge_df = pd.DataFrame([
            {"Step": "1. PV of Explicit FCFF (Years 1-5)", "Value ($M)": dcf["pv_explicit_fcff"]},
            {"Step": "2. Undiscounted Terminal Value (Year 5)", "Value ($M)": dcf["terminal_value_fcff"]},
            {"Step": "3. PV of Terminal Value", "Value ($M)": dcf["pv_tv_fcff"]},
            {"Step": "4. Enterprise Value (1 + 3)", "Value ($M)": dcf["enterprise_value"]},
            {"Step": "5. (+) Opening Cash & Marketable Sec", "Value ($M)": dcf["cash"]},
            {"Step": "6. (-) Opening Term Debt (+ Fin Leases if IREN)", "Value ($M)": -dcf["debt"]},
            {"Step": "7. Implied Equity Value (4 + 5 + 6)", "Value ($M)": dcf["equity_value"]},
            {"Step": f"8. Intrinsic Value / Share ({shares_m:,.3f}M sh)", "Value ($M)": dcf["value_per_share"]},
        ])
        st.dataframe(bridge_df, hide_index=True)
        st.write("**FCFE Cross-Check (Direct Equity Cash Flow Valuation)**")
        st.json({k: v for k, v in fcfe.items()})

    with tab_sens:
        sens = run_dcf_sensitivity(ticker)
        st.write(f"One-at-a-Time Sensitivity vs Base Case (${sens['base_vps']:,.2f}/share)")
        sens_rows = [{"Driver": k, **v} for k, v in sens["drivers"].items()]
        st.dataframe(pd.DataFrame(sens_rows), hide_index=True)

    with tab_checks:
        cf_hist = extract_company_financials(ticker, market_price=mkt_price)
        st.write("**Warren Buffett Quality Checks:**", evaluate_buffett_checks(cf_hist.rows))
        st.write("**Benjamin Graham Defensive Checks:**", evaluate_graham_checks(cf_hist.rows))
        st.write("**Michael Burry Forensic Cash Flow Checks:**", evaluate_burry_checks(cf_hist.rows))


def render_portfolio_builder() -> None:
    st.header("3. Portfolio Builder — Allocation, CAPM Return, Volatility & Covariance")
    st.caption(
        "Build and save an active test portfolio (`st.session_state['active_portfolio']`) across supported securities."
    )

    tickers_all = list(UNIVERSE.keys())
    current_port = st.session_state["active_portfolio"]
    current_w = current_port.weights_by_ticker()

    with st.form("portfolio_builder_form"):
        c1, c2, c3, c4 = st.columns(4)
        total_cap = c1.number_input("Total Capital ($)", min_value=10_000.0, value=float(round(current_port.total_value, 2)), step=50_000.0)
        max_issuer = c2.slider("Max Direct Single-Issuer (%)", 2.0, 50.0, float(current_port.constraints.max_single_issuer_pct), 1.0)
        max_vol = c3.slider("Max Volatility Cap (0=Uncapped, %)", 0.0, 40.0, float(current_port.constraints.max_volatility_pct or 0.0), 1.0)
        target_ret = c4.slider("Target Net Return Hurdle (%)", 2.0, 15.0, float(current_port.constraints.target_net_return_pct), 0.5)

        st.write("**Target Portfolio Weights (%) — automatically checked for sum = 100%** (or normalized on build)")
        w_cols = st.columns(5)
        raw_weights: Dict[str, float] = {}
        for idx, t in enumerate(tickers_all):
            col = w_cols[idx % 5]
            default_pct = round(current_w.get(t, 0.0) * 100.0, 2)
            raw_weights[t] = col.number_input(f"{t} (%)", min_value=0.0, max_value=100.0, value=default_pct, step=1.0, key=f"pb_w_{t}")

        normalize_opt = st.checkbox("Auto-normalize weights to 100% if sum != 100%", value=True)
        submitted = st.form_submit_button("Build & Set Active Portfolio")

    if submitted:
        w_sum = sum(raw_weights.values())
        if w_sum <= 0:
            st.error("Total weight must be positive.")
        else:
            if abs(w_sum - 100.0) > 0.05 and not normalize_opt:
                st.error(f"Weights sum to {w_sum:.2f}%, not 100%. Enable auto-normalize or adjust weights.")
            else:
                norm_weights = {t: v / w_sum for t, v in raw_weights.items() if v > 0}
                constraints = MandateConstraints(
                    preset_name="Dev Custom Portfolio",
                    max_single_issuer_pct=max_issuer,
                    max_volatility_pct=None if max_vol == 0.0 else max_vol,
                    target_net_return_pct=target_ret,
                )
                st.session_state["active_portfolio"] = build_portfolio_from_target_weights(
                    portfolio_id="DEV-CUSTOM",
                    name="Dev Custom Portfolio",
                    total_capital_usd=total_cap,
                    target_weights=norm_weights,
                    constraints=constraints,
                    as_of_date=COMMON_AS_OF_DATE,
                )
                st.session_state["last_trade_impact"] = None
                st.success(f"Active portfolio updated (Total ${total_cap:,.2f}).")

    port = st.session_state["active_portfolio"]
    analytics = analyze_portfolio(port)
    mandate = evaluate_mandate(port, analytics)
    capm = compute_capm_expected_returns(as_of_date=COMMON_AS_OF_DATE)

    fwd = analytics["modeled_forward"]
    hist = analytics["historical_trailing"]
    risk = analytics["parametric_downside_risk"]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Value", f"${analytics['total_value']:,.2f}", f"Cash: {analytics['cash_weight_pct']:.2f}%")
    k2.metric("Modeled Net Return", f"{fwd['net_expected_return_pct']:.2f}%", f"Gross {fwd['gross_expected_return_pct']:.2f}% - {fwd['total_fee_drag_bps']:.1f}bps")
    k3.metric("Annualized Volatility", f"{fwd['annualized_volatility_pct']:.2f}%", f"Beta vs SPY: {hist['portfolio_beta_vs_benchmark']:.3f}")
    k4.metric("Forward Sharpe Ratio", f"{fwd['forward_sharpe_ratio']}", f"vs FEDFUNDS {fwd['capm_params']['cash_rate_fedfunds_pct']:.2f}%")
    k5.metric("95% 1Y Parametric VaR", f"{risk['one_year_95_var_pct']:.2f}%", f"Hist 60m CAGR: {hist['historical_cagr_pct']}%")

    st.info(
        f"**CAPM vs. Historical Separation:** Forward Net Return `{fwd['net_expected_return_pct']:.2f}%` uses "
        f"`R_f(DGS10)={fwd['capm_params']['risk_free_dgs10_pct']:.2f}% + beta * ERP({fwd['capm_params']['erp_pct']:.2f}%)` "
        f"(with fixed-income/cash sleeves mapped to Treasury/credit/FedFunds yields, minus `{fwd['total_fee_drag_bps']:.2f} bps` fee drag). "
        f"Trailing Historical 60m ({hist['window']}): Arith `{hist['historical_ann_arith_return_pct']}%`, CAGR `{hist['historical_cagr_pct']}%`, MaxDD `{hist['historical_max_drawdown_pct']}%`."
    )

    tab_pos, tab_capm, tab_cov, tab_mand = st.tabs([
        "Holdings & Risk Contributions",
        "CAPM & Yield Return Table",
        "Covariance & Correlation Matrices",
        "Mandate & Restrictions Check",
    ])

    with tab_pos:
        pos_rows = []
        rc_map = analytics["risk_contributions_pct"]
        exp_map = analytics["asset_expected_gross_returns_pct"]
        beta_map = analytics["asset_betas"]
        if analytics["cash_balance"] > 0:
            pos_rows.append({
                "Ticker": "CASH",
                "Qty": None,
                "Unadj Px ($)": 1.0,
                "Market Value ($)": analytics["cash_balance"],
                "Weight (%)": analytics["cash_weight_pct"],
                "Beta": 0.0,
                "CAPM/Yield Gross (%)": exp_map.get("CASH"),
                "Risk Contrib (%)": 0.0,
            })
        for p in analytics["positions"]:
            t = p["ticker"]
            pos_rows.append({
                "Ticker": t,
                "Qty": p["quantity"],
                "Unadj Px ($)": p["unadj_price"],
                "Market Value ($)": p["market_value"],
                "Weight (%)": p["weight_pct"],
                "Beta": beta_map.get(t),
                "CAPM/Yield Gross (%)": exp_map.get(t),
                "Risk Contrib (%)": rc_map.get(t, 0.0),
            })
        st.dataframe(pd.DataFrame(pos_rows), hide_index=True)

    with tab_capm:
        capm_rows = [
            {
                "Ticker": t,
                "Asset Class": UNIVERSE[t].asset_class,
                "Beta (60m vs SPY)": round(capm["betas"][t], 4),
                "Modeled Gross Return (%)": round(capm["expected_gross_returns"][t] * 100.0, 2),
                "Expense Ratio (bps)": round(UNIVERSE[t].expense_ratio * 10000.0, 1),
            }
            for t in UNIVERSE
        ]
        st.dataframe(pd.DataFrame(capm_rows), hide_index=True)

    with tab_cov:
        st.write("**Held-Portfolio Correlation Matrix (60m Aligned Monthly Returns)**")
        st.dataframe(pd.DataFrame(analytics["held_correlation_matrix"]))
        st.write("**Held-Portfolio Annualized Covariance Matrix (`corr_ij * vol_i * vol_j`)**")
        st.dataframe(pd.DataFrame(analytics["held_covariance_matrix"]))

    with tab_mand:
        st.write(f"**Mandate Verdict:** `{mandate['overall_verdict']}`")
        st.dataframe(pd.DataFrame(mandate["rules"]), hide_index=True)


def render_trade_simulator() -> None:
    st.header("4. Trade Simulator — Execution Price, Transaction Costs & Restrictions")
    port = st.session_state["active_portfolio"]
    st.caption(f"Simulating trade on `{port.name}` (${port.total_value:,.2f} | Cash ${port.cash_balance:,.2f}) using unadjusted market closes.")

    held_tickers = [h.ticker for h in port.holdings]
    all_tradeable = ALL_MARKET_TICKERS

    c1, c2, c3, c4 = st.columns(4)
    action = c1.selectbox("Action", ["BUY", "SELL", "INCREASE", "DECREASE", "REPLACE"])
    target_ticker = c2.selectbox("Target Security", all_tradeable, index=all_tradeable.index("IREN") if "IREN" in all_tradeable else 0)
    amount_mode = c3.selectbox("Amount Mode", ["dollars", "shares"])
    amount_val = c4.number_input("Trade Amount ($ or shares)", min_value=0.0, value=60_000.0 if amount_mode == "dollars" else 100.0, step=5_000.0 if amount_mode == "dollars" else 25.0)

    c5, c6 = st.columns(2)
    funding_source = c5.selectbox("Funding Source (for BUY/INCREASE/REPLACE)", ["CASH", "SELL_HOLDING", "NEW_CAPITAL"])
    funding_ticker = None
    if funding_source == "SELL_HOLDING" or action == "REPLACE":
        funding_ticker = c6.selectbox("Funding / Replaced Holding", held_tickers if held_tickers else all_tradeable)

    if st.button("Run Trade Simulation"):
        try:
            impact = simulate_trade(
                portfolio=port,
                action=action,
                ticker=target_ticker,
                amount=amount_val,
                amount_mode=amount_mode,
                funding_source=funding_source,
                funding_ticker=funding_ticker,
            )
            st.session_state["last_trade_impact"] = impact
        except ValueError as exc:
            st.error(f"Trade Refused by Engine: {exc}")
            return

    impact = st.session_state.get("last_trade_impact")
    if impact is None:
        st.info("Configure trade parameters and click **Run Trade Simulation** to inspect before-and-after impact.")
        return

    s1, s2, s3, s4, s5 = st.columns(5)
    s1.metric("Executed Shares", f"{impact.executed_shares:,.4f}", f"@ ${impact.execution_unadjusted_price:,.2f}")
    s2.metric("Executed Dollars", f"${impact.executed_dollars:,.2f}", f"Turnover {impact.turnover_pct:.2f}%")
    s3.metric("Tx Cost (10 bps/side)", f"${impact.transaction_cost_usd:,.2f}", f"New Cap: ${impact.new_capital_contribution_usd:,.2f}")
    s4.metric("Net Return Delta", f"{impact.deltas['net_expected_return_pp']:+.2f} pp", f"Vol Delta {impact.deltas['volatility_pp']:+.2f} pp")
    s5.metric("Accounting Check", "PASS" if impact.reconciliation_ok else "FAIL", f"Err ${impact.reconciliation_error_usd:.4f}")

    pre_f = impact.pre_analytics["modeled_forward"]
    post_f = impact.post_analytics["modeled_forward"]
    comp_df = pd.DataFrame([
        {"Metric": "Total Portfolio Value ($)", "Pre-Trade": impact.pre_portfolio.total_value, "Post-Trade": impact.post_portfolio.total_value, "Delta": impact.deltas["total_value_usd"]},
        {"Metric": "Cash Balance ($)", "Pre-Trade": impact.pre_portfolio.cash_balance, "Post-Trade": impact.post_portfolio.cash_balance, "Delta": impact.deltas["cash_balance_usd"]},
        {"Metric": "Modeled Net Return (%)", "Pre-Trade": pre_f["net_expected_return_pct"], "Post-Trade": post_f["net_expected_return_pct"], "Delta": impact.deltas["net_expected_return_pp"]},
        {"Metric": "Annualized Volatility (%)", "Pre-Trade": pre_f["annualized_volatility_pct"], "Post-Trade": post_f["annualized_volatility_pct"], "Delta": impact.deltas["volatility_pp"]},
        {"Metric": "Forward Sharpe Ratio", "Pre-Trade": pre_f["forward_sharpe_ratio"], "Post-Trade": post_f["forward_sharpe_ratio"], "Delta": impact.deltas["forward_sharpe_delta"]},
        {"Metric": "95% 1Y VaR (%)", "Pre-Trade": impact.pre_analytics["parametric_downside_risk"]["one_year_95_var_pct"], "Post-Trade": impact.post_analytics["parametric_downside_risk"]["one_year_95_var_pct"], "Delta": impact.deltas["var_95_pp"]},
        {"Metric": "Max Direct Issuer (%)", "Pre-Trade": impact.pre_analytics["max_direct_issuer_pct"], "Post-Trade": impact.post_analytics["max_direct_issuer_pct"], "Delta": impact.deltas["max_direct_issuer_pp"]},
    ])
    st.dataframe(comp_df, hide_index=True)

    c_pre, c_post = st.columns(2)
    with c_pre:
        st.write(f"**Pre-Trade Mandate:** `{impact.pre_mandate['overall_verdict']}`")
        st.dataframe(pd.DataFrame(impact.pre_mandate["rules"]), hide_index=True)
    with c_post:
        st.write(f"**Post-Trade Mandate:** `{impact.post_mandate['overall_verdict']}`")
        st.dataframe(pd.DataFrame(impact.post_mandate["rules"]), hide_index=True)


def render_stress_test() -> None:
    st.header("5. Corporate-to-Portfolio Stress Test — Full Causal Chain")
    st.caption("Connects corporate DCF driver changes directly into portfolio valuation-convergence, duration, and mandate compliance.")

    port = st.session_state["active_portfolio"]
    impact = st.session_state.get("last_trade_impact")

    c1, c2, c3 = st.columns(3)
    target = c1.selectbox("Corporate Stress Target", ["IREN", "AAPL"])
    base_gm = COMPANY_PROFILES[target]["base_assumptions"]["gross_margin"] * 100.0
    gm_override = c2.slider("Shocked Gross Margin (%)", 20.0, 85.0, max(20.0, round(base_gm - 10.0, 1)), 0.5) / 100.0
    rev_shift = c3.slider("Revenue Growth Shift (pp/yr)", -30.0, 20.0, -10.0, 1.0) / 100.0

    c4, c5, c6 = st.columns(3)
    capex_mult = c4.slider("CapEx Multiplier (x)", 0.50, 2.00, 1.10, 0.05)
    dgs10_shift_bps = c5.slider("10Y Yield Shift (bps)", -100, 250, 50, 25)
    eq_mkt_shock = c6.slider("Broad Equity Market Shock (%)", -30.0, 10.0, -10.0, 1.0) / 100.0

    scen = ScenarioDefinition(
        scenario_id=f"DEV-{target}-STRESS",
        label=f"{target} Custom Corporate + Rate Stress",
        target_ticker=target,
        gross_margin_override=gm_override,
        revenue_growth_shift_pp=rev_shift,
        capex_multiplier=capex_mult,
        dgs10_shift_bps=dgs10_shift_bps,
        equity_market_shock_pct=eq_mkt_shock,
    )

    if impact is not None:
        comp = compare_pre_post_trade_stress(impact.pre_portfolio, impact.post_portfolio, scen, as_of_date=COMMON_AS_OF_DATE)
        st.session_state["last_stress_scenario"] = scen
        st.session_state["last_stress_result"] = comp["post_stress"]
        inc_d = comp.get("incremental_stress_dollar_impact")
        inc_p = comp.get("incremental_stress_pct_impact")
        delta_txt = (
            f"Incremental Stress Delta (Post - Pre): **${inc_d:,.2f}** ({inc_p:+.2f} pp)"
            if inc_d is not None and inc_p is not None
            else "Incremental Stress Delta (Post - Pre): **UNAVAILABLE** (corporate validation failed under scenario)"
        )
        st.info(
            f"Comparing **Pre-Trade** vs **Post-Trade** portfolio under this exact scenario (`compare_pre_post_trade_stress`). "
            f"{delta_txt}"
        )
        col_l, col_r = st.columns(2)
        with col_l:
            st.subheader("Pre-Trade Stress Result")
            _render_single_stress_block(comp["pre_stress"])
        with col_r:
            st.subheader("Post-Trade Stress Result")
            _render_single_stress_block(comp["post_stress"])
    else:
        res = run_corporate_to_portfolio_stress(port, scen, as_of_date=COMMON_AS_OF_DATE)
        st.session_state["last_stress_scenario"] = scen
        st.session_state["last_stress_result"] = res
        _render_single_stress_block(res)


def _render_single_stress_block(res: Dict[str, Any]) -> None:
    if not res["corporate_validation_passed"]:
        st.error(f"Corporate Validation Failed -> Propagated as `{res['portfolio_scenario_status']}`: {res.get('corporate_error')}")
        st.json(res["mandate_evaluation"])
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Base DCF -> Shocked DCF", f"${res['corporate_base_dcf_vps']:.2f} -> ${res['corporate_shocked_price_floor']:.2f}", f"Raw ${res['corporate_shocked_dcf_vps_raw']:.2f}")
    k2.metric("Stock Convergence Shock", f"{res['stock_valuation_convergence_shock_pct']:+.2f}%", f"vs Mkt ${res['actual_market_price']:.2f}")
    k3.metric("Portfolio Impact ($)", f"${res['portfolio_dollar_impact']:,.2f}", f"{res['portfolio_pct_impact']:+.2f}%")
    k4.metric("Mandate Verdict", res["mandate_evaluation"]["overall_verdict"])

    st.write("**Step-by-Step Position Shock Breakdown**")
    st.dataframe(pd.DataFrame(res["position_impacts"]), hide_index=True)
    st.write("**Mandate Rules Under Stress (`O3_SCENARIO_LOSS` updated)**")
    st.dataframe(pd.DataFrame(res["mandate_evaluation"]["rules"]), hide_index=True)


def render_validation_center() -> None:
    st.header("6. Validation Center — Live Test Execution & Independent Audits")
    st.caption("Executes the repository's unit test suite and independent known-answer formula checks live (no hardcoded outputs).")

    if st.button("Execute Live Test Suite & Independent Audits"):
        loader = unittest.TestLoader()
        suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py")

        t0 = time.perf_counter()
        result = unittest.TestResult()

        # Collect per-test execution status cleanly via a custom TestResult subclass
        records: List[Dict[str, Any]] = []

        class _RecordingResult(unittest.TextTestResult):
            def addSuccess(self, test):
                super().addSuccess(test)
                records.append({"Test": str(test), "Status": "PASS", "Detail": ""})

            def addFailure(self, test, err):
                super().addFailure(test, err)
                records.append({"Test": str(test), "Status": "FAIL", "Detail": self._exc_info_to_string(err, test)})

            def addError(self, test, err):
                super().addError(test, err)
                records.append({"Test": str(test), "Status": "ERROR", "Detail": self._exc_info_to_string(err, test)})

        runner = unittest.TextTestRunner(stream=io.StringIO(), resultclass=_RecordingResult, verbosity=0)
        result = runner.run(suite)
        elapsed = time.perf_counter() - t0

        passed = result.testsRun - len(result.failures) - len(result.errors)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tests Run", result.testsRun)
        c2.metric("Passed", passed)
        c3.metric("Failed / Errors", len(result.failures) + len(result.errors))
        c4.metric("Duration", f"{elapsed:.3f}s")

        st.dataframe(pd.DataFrame(records), hide_index=True)

    st.subheader("Live Independent Known-Answer Cross-Check (No Shared Production Math)")
    syn_act = calculate_fcff_dcf(SYNTHETIC_DCF_PROFILE)
    # Direct inline scalar arithmetic for the synthetic fixture (10..14 FCFF @ 10% WACC, 2% g)
    exp_pvs = [fcff / ((1.10) ** idx) for idx, fcff in enumerate([10.0, 11.0, 12.0, 13.0, 14.0], start=1)]
    exp_tv = 14.0 * 1.02 / (0.10 - 0.02)
    exp_pv_tv = exp_tv / (1.10 ** 5)
    exp_ev = sum(exp_pvs) + exp_pv_tv
    exp_eq = exp_ev + 20.0 - 50.0
    exp_vps = exp_eq / 10.0
    syn_df = pd.DataFrame([
        {"Metric": "PV Explicit FCFF ($M)", "Engine": syn_act["pv_explicit_fcff"], "Independent": round(sum(exp_pvs), 6), "Diff": round(syn_act["pv_explicit_fcff"] - sum(exp_pvs), 6)},
        {"Metric": "Terminal Value ($M)", "Engine": syn_act["terminal_value_fcff"], "Independent": round(exp_tv, 6), "Diff": round(syn_act["terminal_value_fcff"] - exp_tv, 6)},
        {"Metric": "PV of TV ($M)", "Engine": syn_act["pv_tv_fcff"], "Independent": round(exp_pv_tv, 6), "Diff": round(syn_act["pv_tv_fcff"] - exp_pv_tv, 6)},
        {"Metric": "Enterprise Value ($M)", "Engine": syn_act["enterprise_value"], "Independent": round(exp_ev, 6), "Diff": round(syn_act["enterprise_value"] - exp_ev, 6)},
        {"Metric": "Equity Value ($M)", "Engine": syn_act["equity_value"], "Independent": round(exp_eq, 6), "Diff": round(syn_act["equity_value"] - exp_eq, 6)},
        {"Metric": "Intrinsic Value/Share ($)", "Engine": syn_act["value_per_share"], "Independent": round(exp_vps, 6), "Diff": round(syn_act["value_per_share"] - exp_vps, 6)},
    ])
    st.dataframe(syn_df, hide_index=True)

    st.subheader("Verified System Limitations & Boundaries")
    st.warning(
        "- **ETF Look-Through Unavailable:** `M7_LOOKTHROUGH_ISSUER` is reported honestly as `UNAVAILABLE` because ETF constituent weights are not in local snapshots.\n"
        "- **Local Price Cache Dependency:** Portfolio-level monthly `historical_cagr_pct` and `historical_max_drawdown_pct` return `None` in a fresh GitHub clone until `scripts/fetch_all_data.py` reconstructs `data/cache/prices/`.\n"
        "- **DCF Coverage Scope:** Full DCF is validated for `IREN` and `AAPL`. `JPM` is refused on bank accounting methodology; `NVDA`, `MSFT`, `COST` are deferred cleanly (`DCF_NOT_IMPLEMENTED`).\n"
        "- **WACC Modeling Convention:** Base WACC (`10.0%` IREN, `9.0%` AAPL) is an explicit profile input rather than auto-recomputed from trailing 60m CAPM weights.\n"
        "- **AI Provider Mode:** Live Purdue GenAI Studio calls require `GENAI_API_KEY` locally; otherwise the AI Intelligence Center falls back cleanly to Manual Protocol prompts."
    )


def _display_ai_outcome(slot_key: str, active_port) -> None:
    """Render standardized AI status, validation report, manual prompt fallback, and payload."""
    res = st.session_state["ai_results"].get(slot_key)
    if not res:
        return
    env = res["envelope"]
    val = res["validation"]
    stale = is_analysis_stale(res, active_port)

    c1, c2, c3 = st.columns(3)
    c1.metric("Response Mode", env.response_mode)
    c2.metric("Validation Status", "STALE" if stale and val.is_valid else val.status)
    c3.metric("Model / Signature", f"{env.model} ({res['portfolio_signature']})")

    if stale:
        st.warning("STALE CONTEXT: The active portfolio changed after this response was generated. Re-run for current figures.")
    if val.errors:
        st.error("Validation / Provider Errors:\n- " + "\n- ".join(val.errors))
    if val.rejected_claims:
        st.warning(f"Rejected Unverified Claims: {', '.join(val.rejected_claims)}")
    if val.warnings:
        st.info("Validation Warnings:\n- " + "\n- ".join(val.warnings))

    bundle = res.get("manual_prompt_bundle") or {}
    if bundle:
        with st.expander("Manual AI Protocol Fallback (Purdue GenAI Studio Web UI Prompt)"):
            st.write(bundle.get("instructions", ""))
            st.text_area("Copy Combined Prompt", value=bundle.get("combined_prompt", ""), height=200, key=f"mp_prompt_{slot_key}")

    if val.is_valid and env.parsed_json is not None:
        st.subheader("Validated Structured AI Output")
        st.json(env.parsed_json)


def render_ai_intelligence_center() -> None:
    st.header("7. AI Intelligence Center — Grounded Purdue GenAI Studio Verification")
    port = st.session_state["active_portfolio"]
    active_sig = compute_portfolio_signature(port)
    cfg = get_ai_config()
    rl = get_rate_limit_status()

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("API Key Configured", "YES (Local)" if cfg["api_key_configured"] else "NO (Manual Fallback)")
    k2.metric("Selected Model", cfg["model"])
    k3.metric("Quota (20 req/min)", f"{rl['remaining_last_60s']}/{rl['limit_per_min']} left")
    k4.metric("Active Portfolio Sig", active_sig)
    k5.metric("As-Of Cutoff", port.as_of_date)

    st.caption(f"Endpoint: `{cfg['chat_endpoint']}` | Never labels mock/manual fallback responses as LIVE_API.")
    if not cfg["api_key_configured"]:
        st.info(
            "Local `GENAI_API_KEY` is empty or unset in `.env`. Paste your Purdue GenAI Studio key into `.env` (`Ctrl+S`), "
            "or paste a Web UI JSON response below to test Manual AI Protocol."
        )

    manual_override = st.text_area(
        "Optional: Paste Manual Purdue GenAI Studio JSON Response (leave blank to call live API)",
        height=100,
        key="ai_manual_json_input",
    )
    manual_arg = manual_override.strip() or None

    tab_p, tab_c, tab_t, tab_s, tab_crit, tab_r, tab_q = st.tabs([
        "1. Portfolio Analyst",
        "2. Corporate Research & Scenarios",
        "3. Trade Analyst",
        "4. Risk & Stress Analyst",
        "5. Critical Reviewer",
        "6. Executive Report",
        "Ask Your Portfolio",
    ])

    with tab_p:
        if st.button("Generate Portfolio Analysis"):
            with st.spinner("Running AI Portfolio Analyst via Purdue GenAI Studio..."):
                st.session_state["ai_results"]["portfolio"] = generate_portfolio_analysis(
                    port,
                    manual_raw_response=manual_arg,
                )
        _display_ai_outcome("portfolio", port)

    with tab_c:
        corp_t = st.selectbox("Select Equity for 10-K Disclosure, Screens & DCF Research", list(SUPPORTED_EQUITIES), key="ai_corp_ticker")
        if st.button("Generate Corporate Research Analysis"):
            with st.spinner(f"Analyzing SEC filings & DCF for {corp_t}..."):
                st.session_state["ai_results"]["corporate"] = generate_corporate_research(
                    corp_t,
                    portfolio=port,
                    manual_raw_response=manual_arg,
                )
        corp_res = st.session_state["ai_results"].get("corporate")
        _display_ai_outcome("corporate", port)
        if corp_res and corp_res["validation"].validated_scenarios:
            st.subheader("Load-Bearing Step 6-8: Human Confirmation of AI-Proposed Scenario")
            scen_prop = corp_res["validation"].validated_scenarios[0]
            st.json(scen_prop)
            confirmed = st.checkbox("I reviewed this evidence-backed AI scenario and approve executing it deterministically.", key="ai_scen_confirm")
            if st.button("Execute Confirmed Scenario in DCF & Stress Engine", disabled=not confirmed):
                raw_docs = corp_res["context"].get("_raw_disclosures_for_validator", {})
                bridge_out = execute_confirmed_scenario_proposal(
                    portfolio=port,
                    proposal=scen_prop,
                    human_confirmed=True,
                    raw_item_1a=raw_docs.get("item_1a", ""),
                    raw_item_7=raw_docs.get("item_7", ""),
                )
                st.session_state["last_stress_scenario"] = bridge_out["scenario_definition"]
                st.session_state["last_stress_result"] = bridge_out["stress_result"]
                st.success("Confirmed AI scenario executed deterministically! Switch to Tab 4 (Risk & Stress Analyst) or Tab 5 (Critical Reviewer).")
                st.json(bridge_out["stress_result"])

    with tab_t:
        impact = st.session_state.get("last_trade_impact")
        if impact is None:
            st.info("Simulate a trade in Section 4 first to enable Explain Latest Trade.")
        elif st.button("Explain Latest Trade"):
            with st.spinner("Running AI Trade Analyst..."):
                st.session_state["ai_results"]["trade"] = generate_trade_analysis(
                    impact,
                    active_portfolio=port,
                    manual_raw_response=manual_arg,
                )
        _display_ai_outcome("trade", port)

    with tab_s:
        s_res = st.session_state.get("last_stress_result")
        s_def = st.session_state.get("last_stress_scenario")
        if s_res is None or s_def is None:
            st.info("Run a stress test in Section 5 (or confirm an AI scenario in Tab 2) to enable Analyze Stress-Test Results.")
        elif st.button("Analyze Stress-Test Results"):
            with st.spinner("Running AI Risk & Stress Analyst..."):
                st.session_state["ai_results"]["stress"] = generate_stress_analysis(
                    port,
                    s_def,
                    s_res,
                    manual_raw_response=manual_arg,
                )
        _display_ai_outcome("stress", port)

    with tab_crit:
        if st.button("Run Critical Contradiction Review"):
            with st.spinner("Synthesizing cross-component contradictions..."):
                st.session_state["ai_results"]["critical"] = generate_critical_review(
                    portfolio=port,
                    trade_impact=st.session_state.get("last_trade_impact"),
                    stress_result=st.session_state.get("last_stress_result"),
                    manual_raw_response=manual_arg,
                )
        crit_res = st.session_state["ai_results"].get("critical")
        if crit_res:
            with st.expander("Deterministic Cross-Component Tensions Passed to Reviewer"):
                st.json(crit_res["context"].get("detected_tensions", []))
        _display_ai_outcome("critical", port)

    with tab_r:
        if st.button("Generate Executive Report"):
            with st.spinner("Drafting 12-Section Executive Portfolio Summary..."):
                st.session_state["ai_results"]["report"] = generate_executive_report(
                    portfolio=port,
                    trade_impact=st.session_state.get("last_trade_impact"),
                    stress_result=st.session_state.get("last_stress_result"),
                    manual_raw_response=manual_arg,
                )
        rep_res = st.session_state["ai_results"].get("report")
        _display_ai_outcome("report", port)
        if rep_res and rep_res["validation"].is_valid and rep_res["envelope"].parsed_json:
            md_body = rep_res["envelope"].parsed_json.get("report_markdown", "")
            st.markdown(md_body)
            st.download_button(
                "Download Executive Report (.md)",
                data=md_body,
                file_name=f"executive_report_{active_sig}.md",
                mime="text/markdown",
            )

    with tab_q:
        q_default = "Why is my portfolio risky and which investment restrictions am I violating?"
        question = st.text_input("Ask Your Portfolio", value=q_default, key="ai_ask_q")
        if st.button("Ask Portfolio AI"):
            with st.spinner("Querying Ask Your Portfolio AI..."):
                st.session_state["ai_results"]["ask"] = answer_portfolio_question(
                    port,
                    question,
                    manual_raw_response=manual_arg,
                )
        _display_ai_outcome("ask", port)


def main() -> None:
    _ensure_session_state()
    st.sidebar.title("Portfolio Intelligence AI")
    st.sidebar.caption("Phase 2C Verification Dashboard (Minimal UI)")
    selected = st.sidebar.radio("Verification Sections", SECTIONS)
    st.sidebar.markdown("---")
    port = st.session_state["active_portfolio"]
    st.sidebar.write(f"**Active Portfolio:** {port.name}")
    st.sidebar.write(f"**Total Value:** ${port.total_value:,.2f}")
    st.sidebar.write(f"**As-Of Cutoff:** {COMMON_AS_OF_DATE}")

    if selected == SECTIONS[0]:
        render_data_inspector()
    elif selected == SECTIONS[1]:
        render_corporate_valuation()
    elif selected == SECTIONS[2]:
        render_portfolio_builder()
    elif selected == SECTIONS[3]:
        render_trade_simulator()
    elif selected == SECTIONS[4]:
        render_stress_test()
    elif selected == SECTIONS[5]:
        render_validation_center()
    elif selected == SECTIONS[6]:
        render_ai_intelligence_center()


if __name__ == "__main__":
    main()
