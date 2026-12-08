# Locked Changed-Input Record (Human AI-Off Prediction Template)

**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026)  
**Lead Analyst / Author:** Elliot Rivera  
**Frozen Application Baseline:** Commit `6b396e1` (Tag: `phase3-freeze-6b396e1`)  
**Common Data Cutoff (`as_of_date`):** `2026-12-04`  
**Experiment Status:** `PREDICTION LOCKED & CONFIRMED (Before Step 2 Execution)` *(Section 3 confirmed AI-off and committed/pushed prior to execution.)*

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

## 4. Actual Execution & Post-Run Reconciliation *(LOCKED Until Section 3 Is Committed & Pushed)*

- **Prediction Commit Hash (Before Execution):** `[TBD]`
- **Execution Commit Hash:** `[TBD]`
- **Actual IREN DCF / Refusal Outcome:** `[LOCKED]`
- **Actual Portfolio Dollar & Percentage Impact:** `[LOCKED]`
- **Actual Mandate / Downside Alert Status:** `[LOCKED]`
- **Predicted vs. Actual Comparison & Surprises:** `[LOCKED]`
- **Actual Committee Decision Taken & Reversal Trigger:** `[LOCKED]`
