# Locked Changed-Input Record (Human AI-Off Prediction Template)

**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026)  
**Lead Analyst / Author:** Elliot Rivera  
**Frozen Application Baseline:** Commit `6b396e1` (Tag: `phase3-freeze-6b396e1`)  
**Common Data Cutoff (`as_of_date`):** `2026-12-04`  
**Experiment Status:** `EXECUTED & RECONCILED (Section 3 Prediction Preserved Verbatim)` *(Locked prediction committed & pushed at `9d5c495` prior to execution.)*

---

## 1. Documented Baseline Inputs (Known State Before Experiment)

### Portfolio Baseline (`PI-DEMO-01` — Balanced Institutional Portfolio)
- **Total Capital:** `$1,000,000`
- **Holdings:**
  - `SPY`: `50.0%` (`$500,000`)
  - `IEF`: `25.0%` (`$250,000`)
  - `AAPL`: `10.0%` (`$100,000`)
  - `IREN`: `5.0%` (`$50,000`)
  - `CASH`: `10.0%` (`$100,000`)
- **Baseline Portfolio Metrics & Rules (`Custom Balanced Portfolio`):**
  - Modeled net expected annual return: `8.50%` (`$85,019` expected annual gain)
  - Annualized volatility: `15.03%` (`IREN` is `5.0%` of capital but drives `32.42%` of portfolio risk)
  - Mandate status: `NON-COMPLIANT` (`AAPL` at `10.00%` breaches the `8.00%` single-stock cap; ETF look-through `M7_LOOKTHROUGH_ISSUER` is `UNAVAILABLE`)
  - Downside stress alert threshold (`downside_alert_pct`): `10.0%`

### Corporate & Macro Baseline (`IREN` — FY2026 Form 10-K, filed `2026-08-27`)
- **FY26 Actual Revenue:** `$707.01M`
- **Base Revenue Growth (`FY27E–FY31E`):** `[+100%, +50%, +30%, +15%, +10%]`
- **Base Cash Gross Margin:** `70.0%` (`0.700`)
- **Base CapEx Schedule (`FY27E–FY31E`, `capex_multiplier = 1.00`):** `[$2,500M, $1,500M, $1,000M, $700M, $600M]`
- **Valuation & Balance Sheet Anchors:** `WACC = 10.0%`, `Terminal Growth = 2.5%`, Minimum Cash Reserve Floor = `$500.0M`
- **Baseline Output Anchor:** Base FCFF DCF = `$8.26/share` vs. `2026-12-04` market close of `$14.48/share` (`-42.96%` gap)
- **Baseline 10-Year Treasury Yield (`DGS10`):** `5.08%`

---

## 2. Locked Changed-Input Experiment Settings (`ScenarioDefinition`)

- **Scenario ID:** `locked_iren_cost_capex_rate_shock`
- **Target Company (`target_ticker`):** `IREN`
- **Changed Inputs (5 simultaneous shifts):**
  1. `gross_margin_override`: `0.64` *(Cash gross margin drops `-6.0 pp` from `70.0%` to `64.0%`)*
  2. `revenue_growth_shift_pp`: `-0.08` *(Annual revenue growth drops `-8.0 pp/yr` across `FY27E–FY31E`)*
  3. `capex_multiplier`: `1.10` *(Annual CapEx spending increases `+10%` across `FY27E–FY31E`)*
  4. `dgs10_shift_bps`: `+75` *(10-Year Treasury yield rises `+75 bps` from `5.08%`)*
  5. `equity_market_shock_pct`: `-0.06` *(Broad equity market shock of `-6.0%`)*

---

## 3. Human AI-Off Prediction *(Completed by Elliot BEFORE Running Experiment or AI)*

**Prediction Author:** Elliot Rivera  
**Prediction Date / Timestamp:** `2026-12-08 17:28 EST`  
**AI Assistance Used for This Prediction:** `NONE (100% Human AI-Off Prediction — explicitly confirmed by Elliot Rivera prior to commit/push)`

### Question 1 — What happens to IREN's business valuation and cash floor?
In plain English, do you expect IREN's FCFF intrinsic value per share (currently `$8.26`) to go up, go down, or trigger a model refusal (for example, breaching the `$500M` minimum cash reserve floor or turning Year-5 FCFF negative)? Briefly explain why.

> **Elliot's Prediction:**  
> I expect IREN's intrinsic value to decrease below $8.26 because weaker financial performance would reduce its expected future cash flows.

### Question 2 — Which holdings lose money in the portfolio, and which one drives the biggest loss?
Across `SPY (50%)`, `IEF (25%)`, `AAPL (10%)`, `IREN (5%)`, and `CASH (10%)`:
- Do you expect total portfolio value (`$1,000,000`) to increase or decrease under this combined shock?
- Which holding do you expect to have the **largest dollar loss**, and which holding do you expect to have the **largest percentage drop**?

> **Elliot's Prediction:**  
> I expect the overall portfolio to lose money. SPY could lose the most in dollar terms because of its larger allocation, while IREN could lose the most in percentage terms because of its higher risk.

### Question 3 — What happens to the portfolio's downside alert and rule status?
Do you expect this scenario to:
- Breach the portfolio's `10.0%` downside alert threshold (`downside_alert_pct`), stay inside `10.0%`, or show `UNAVAILABLE` (if IREN's DCF refuses)?

> **Elliot's Prediction:**  
> I predict the portfolio will lose less than 10% because diversification, bonds, and cash should help offset equity losses.

### Question 4 — Predicted Decision Effect (Before Seeing Any Output)
If the actual run matches your prediction above, what concrete investment-committee action would you take on the `$1,000,000` portfolio (`PI-DEMO-01`) — such as holding, trimming/selling `IREN`, fixing `AAPL`, adjusting `IEF`, or raising cash — and what specific trigger would cause you to reverse that decision later?

> **Elliot's Prediction:**  
> I would prefer to wait before approving the portfolio. I would reconsider if market conditions improved, IREN's valuation recovered, and the portfolio demonstrated an acceptable level of risk.

*Disclaimer recorded by Elliot:* These are hypothetical academic predictions, not calculated results. Actual outcomes could differ.

---

## 4. Actual Execution & Post-Run Reconciliation

- **Prediction Lock Commit Hash (Before Execution):** `9d5c495b5f903eae48e37fe54f192bd98d8a651b` (`9d5c495`)
- **Prediction Lock Timestamp:** `2026-12-08T17:39:36-05:00` (`2026-12-08T22:39:36Z`)
- **Permanent GitHub Prediction Link:** [`docs/locked-changed-input-record.md @ 9d5c495`](https://github.com/river313/Portfolio-Intelligence-AI/blob/9d5c495b5f903eae48e37fe54f192bd98d8a651b/docs/locked-changed-input-record.md)
- **Frozen Engine Baseline Executed:** Tag `phase3-freeze-6b396e1` / `main` (`as_of_date = 2026-12-04`)

### 4.1 Exact Deterministic Execution Results (`locked_iren_cost_capex_rate_shock`)

1. **Corporate Pro-Forma & DCF Outcome (`IREN`):**
   - **3-Statement Articulation:** Balance sheet balanced (`abs(Assets - Liab_Equity) <= 1.82e-12M`) across all five projected years (`FY2027E–FY2031E`).
   - **Operating & Cash Trajectory (vs. Baseline `70%` GM, `[100%, 50%, 30%, 15%, 10%]` Rev Growth, `$6,300.00M` 5-Yr CapEx):**
     - **FY2027E:** Revenue `$1,357.45M`, Gross Profit `$868.77M`, EBIT `-$183.07M`, Net Income `-$329.38M`, CapEx `$2,750.00M`, Ending Cash `$1,463.95M` (`min_cash_pass = True`)
     - **FY2028E:** Revenue `$1,927.58M`, Gross Profit `$1,233.65M`, EBIT `-$80.47M`, Net Income `-$363.88M`, CapEx `$1,650.00M`, Facility Draw `$568.46M`, Ending Cash `$500.00M` (`min_cash_pass = True`)
     - **FY2029E:** Revenue `$2,351.65M`, Gross Profit `$1,505.06M`, EBIT `+$68.32M`, Net Income `-$264.94M`, CapEx `$1,100.00M`, Facility Draw `$839.11M`, Ending Cash `$500.00M` (`min_cash_pass = True`)
     - **FY2030E:** Revenue `$2,516.27M`, Gross Profit `$1,610.41M`, EBIT `+$189.50M`, Net Income `-$176.10M`, CapEx `$770.00M`, Facility Draw `$453.47M`, Ending Cash `$500.00M` (`min_cash_pass = True`)
     - **FY2031E:** Revenue `$2,566.59M`, Gross Profit `$1,642.62M`, EBIT `+$217.86M`, Net Income `-$156.96M`, CapEx `$660.00M`, Facility Draw `$138.96M`, **Ending Cash `$282.66M`** (`min_cash_pass = False`)
   - **Hard DCF Model Refusal:** `calculate_fcff_dcf()` refused to produce a point valuation and raised:  
     `MODEL REFUSAL (IREN): Cash $282.66M < min floor $500.00M in FY2031E.` (`dcf_result = None`)

2. **Portfolio & Cross-Asset Stress Bridge Outcome (`PI-DEMO-01`, `$1,000,000`):**
   - `corporate_validation_passed`: `false`
   - `corporate_error`: `MODEL REFUSAL (IREN): Cash $282.66M < min floor $500.00M in FY2031E.`
   - `portfolio_scenario_status`: `UNAVAILABLE` *(The engine intentionally refuses to report a partial or fabricated dollar/percentage portfolio loss when a held target company fails corporate solvency validation.)*
   - `portfolio_dollar_impact`: `null` (`UNAVAILABLE`)
   - `portfolio_pct_impact`: `null` (`UNAVAILABLE`)
   - **Individual Holding Dollar / % Impacts:** Not reported (`UNAVAILABLE` at portfolio bridge level because `IREN` shock failed corporate validation; no alternative scenario was substituted).

3. **Investment Restrictions (`Custom Balanced Portfolio` Mandate Evaluation):**
   - `overall_verdict`: **`NON-COMPLIANT (1 mandatory rule failure(s))`**
   - **Mandatory Failure (`FAIL`):** `M6_DIRECT_ISSUER_CAP` — Apple Inc. (`AAPL`) at `10.00%` exceeds `<= 8.00%` ceiling (`+$20,000.00` excess).
   - **Mandatory Passes (`PASS`):** `M1_FULL_INVESTMENT` (`100.00%`), `M2_LONG_ONLY` (`min weight 5.00% >= 0%`), `M4_RESERVE_FLOOR` (`35.00% >= 3.00%`), `M5_LIQUIDITY` (`100.00% >= 90.00%`).
   - **Unavailable Governance Checks (`UNAVAILABLE`):**
     - `M7_LOOKTHROUGH_ISSUER`: ETF (`SPY`/`IEF`) constituent look-through weights unavailable.
     - `O3_SCENARIO_LOSS` (`<= 10.00%` downside alert): **`UNAVAILABLE`** (because corporate validation failed, leaving total scenario loss undetermined rather than silently passing).

---

### 4.2 Structured Prediction vs. Actual Comparison (Step 3)

| Area | Original Human Prediction (Locked at `9d5c495`, AI Off) | Actual Deterministic Result | Assessment | Financial Explanation of Differences | Effect on Investment Decision | Supporting Numerical Evidence |
|---|---|---|---|---|---|---|
| **1. Company Valuation (`IREN`)** | *"I expect IREN's intrinsic value to decrease below \$8.26 because weaker financial performance would reduce its expected future cash flows."* | **Hard Model Refusal:** `MODEL REFUSAL (IREN): Cash $282.66M < min floor $500.00M in FY2031E.` (`dcf_result = None`) | **Partially Correct** | Your directional intuition was accurate—cutting gross margin by `-6 pp`, revenue growth by `-8 pp/yr`, and raising CapEx by `+10%` sharply compressed cash generation. However, instead of yielding a lower positive DCF price (e.g., `$1–$7`), `$6,930.00M` in cumulative FY27–31E CapEx plus operating losses (`FY27E EBIT -$183.07M`, `FY28E EBIT -$80.47M`) depleted liquidity below the `$500.00M` covenant floor in FY31E (`$282.66M`), triggering a fail-closed liquidity refusal. | Sharpens caution from "lower intrinsic value" to **solvency/liquidity fragility**: if CapEx cannot flex downward when AI revenue slows, equity value is exposed to financing/covenant distress rather than smooth DCF compression. | Baseline `IREN` DCF: `$8.26/sh` (`$14.48` mkt close); Locked CapEx total: `$6,930.00M` vs `$6,300.00M` base; FY31E Cash: `$282.66M < $500.00M` floor; cumulative facility draws across FY28–31E (`$568.46M`, `$839.11M`, `$453.47M`, `$138.96M`). |
| **2. Portfolio & Holding Impacts (`PI-DEMO-01`)** | *"I expect the overall portfolio to lose money. SPY could lose the most in dollar terms because of its larger allocation, while IREN could lose the most in percentage terms because of its higher risk."* | `portfolio_scenario_status = UNAVAILABLE`; `portfolio_dollar_impact = null`; `portfolio_pct_impact = null` | **Not Evaluable (`UNAVAILABLE`)** | Because `IREN` (`5.0%` / `$50,000`) failed the corporate minimum-cash floor, `scenario_bridge.py` blocked portfolio aggregation so a partial equity/bond shock (from `-6%` equity and `+75 bps` `DGS10`) would not be mistaken for complete portfolio stress. Conceptually, your intuition about `SPY` (`50%` weight at `-6%` equity) driving large dollar drawdown while `IREN` bears severe equity distress aligns with the underlying model mechanics, but an official cross-component number cannot be printed under corporate failure. | Reinforces why portfolio risk cannot be signed off via simple partial arithmetic when a held single stock (`32.42%` of baseline portfolio variance from just `5%` capital) faces tail cash-burn risk. | `PI-DEMO-01`: `SPY 50%` (`$500k`), `IEF 25%` (`$250k`), `AAPL 10%` (`$100k`), `IREN 5%` (`$50k`), `CASH 10%` (`$100k`); `IREN` baseline risk share `32.42%`; bridge status `UNAVAILABLE`. |
| **3. Investment Restrictions (`<= 10.0%` Alert & Compliance)** | *"I predict the portfolio will lose less than 10% because diversification, bonds, and cash should help offset equity losses."* | `overall_verdict = NON-COMPLIANT`; `O3_SCENARIO_LOSS` (`<= 10.00%`) = **`UNAVAILABLE`**; `M6` (`AAPL`) = **`FAIL`** (`10.00% > 8.00%`) | **Incorrect / Not Evaluable (`UNAVAILABLE`)** | Two mechanisms worked against a clean `<10%` pass: (1) Under a **`+75 bps` Treasury yield rise**, `IEF` (`25%` weight, ~`7.30 yr` effective duration) incurs duration price loss rather than acting as a flight-to-safety rally hedge against the `-6%` equity shock; and (2) `IREN`'s corporate refusal forces `O3_SCENARIO_LOSS` to `UNAVAILABLE`, while `AAPL` (`10.00%`) already leaves the portfolio `NON-COMPLIANT` on mandatory `M6_DIRECT_ISSUER_CAP` (`<= 8.00%`) even before stress runs. | Prevents relying on bonds or partial diversification as an automatic shield during rate-hike + growth-slowdown regimes, and makes fixing the mandatory `AAPL > 8%` breach a prerequisite before any committee approval. | `M6_DIRECT_ISSUER_CAP`: `AAPL 10.00%` vs `<= 8.00%` (`+$20,000` excess); `O3_SCENARIO_LOSS`: `UNAVAILABLE` (limit `<= 10.00%`); `M7_LOOKTHROUGH_ISSUER`: `UNAVAILABLE`. |
| **4. Investment Decision & Reversal Triggers** | *"I would prefer to wait before approving the portfolio. I would reconsider if market conditions improved, IREN's valuation recovered, and the portfolio demonstrated an acceptable level of risk."* | **Decision Confirmed & Strengthened:** Portfolio remains **`NON-COMPLIANT`** (mandatory `AAPL` breach + `UNAVAILABLE` downside scenario). | **Confirmed (Judgment Validated)** | Wait/defer stance is validated on two independent grounds: (a) the baseline portfolio already fails mandatory `M6` (`AAPL 10% > 8%`), and (b) stressed IREN operating economics violate the `$500M` liquidity floor (`$282.66M` in FY31E). Note: baseline `PI-DEMO-01` has `O1_MAX_VOL = Uncapped`, so "acceptable level of risk" should be formalized with explicit quantitative limits (e.g., `AAPL <= 8%`, IREN sizing trimmed, and `IREN` liquidity buffer verified). | **Committee Posture:** **DEFER / DO NOT APPROVE `PI-DEMO-01` as currently structured.** Reconsider only after: (1) `AAPL` is trimmed `<= 8.00%` (`M6 PASS`), (2) `IREN` CapEx/contract visibility keeps projected cash `>= $500M` under `-6pp` margin / `-8pp` growth stress, and (3) stressed portfolio loss is measurable and `<= 10.0%`. | Baseline `AAPL 10.00% > 8.00%`; `IREN` baseline DCF `$8.26` vs `$14.48` (`-42.96%` gap); `IREN` stress cash `$282.66M < $500.00M`. |

---

## 5. Post-Experiment Clarification & Authorship Verification Note *(Added After Execution; Original Sections 1–4 Unmodified)*

1. **Formal Evaluation Status of Quantitative Predictions:**
   - **IREN Valuation (`< $8.26` prediction):** Because `calculate_fcff_dcf()` raised a hard model refusal when FY2031E modeled ending cash fell to `$282.66M < $500.00M` (`min_cash = 500.0` modeling constraint in `core/corporate_dcf.py`, not an external contractual debt covenant unless supported by separate legal source evidence), a stressed point valuation could not be computed (`dcf_result = None`). Accordingly, the predicted lower `IREN` valuation was **not quantitatively evaluable** (`Not Evaluable`), even though directional operating cash pressure occurred.
   - **Portfolio Loss Below `10%` (`O3_SCENARIO_LOSS`):** Because `scenario_bridge.py` propagated the corporate refusal as `UNAVAILABLE`, the predicted portfolio loss below `10%` is **`Not Evaluable`** (`UNAVAILABLE`), **not proven incorrect**.
   - **Individual Holding Losses:** Downside dollar and percentage impacts for `SPY`, `IEF`, `AAPL`, and `IREN` were **`UNAVAILABLE`** under corporate refusal propagation (the partial equity/bond shock was withheld rather than substituting an incomplete figure).
   - **Defer-Approval Decision Support:** Elliot's predicted wait/defer posture was **supported** on two concrete observed findings: the FY2031E corporate liquidity-floor failure under combined margin/growth/CapEx stress and the pre-existing mandatory `AAPL` single-issuer breach (`10.00% > 8.00%`).
2. **AI-Off Process Declaration Review Flag (For Elliot's Verification Before Final Submission):**
   - Section 3 above records Elliot Rivera's submitted prediction text (`2026-12-08 17:28 EST`) verbatim as committed prior to execution at `9d5c495` following Elliot's explicit chat confirmation. **Flagged for final human review:** Elliot should verify before Brightspace submission that Section 3's `"NONE (100% Human AI-Off Prediction)"` wording accurately reflects his actual offline prediction process (separate from ChatGPT and Antigravity's engineering assistance on the experiment template and codebase).
