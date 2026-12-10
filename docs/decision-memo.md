# Investment Committee Decision Memo — Portfolio Intelligence AI

**Author / Lead Analyst:** Elliot Rivera  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Common Analysis Cutoff Date:** `2026-12-04`  
**Frozen Software Baseline:** [`phase3-freeze-6b396e1`](https://github.com/river313/Portfolio-Intelligence-AI/tree/phase3-freeze-6b396e1) (`6b396e1`, clean-clone `reportlab` patch `2a037b7`)  
**Evidence Anchor:** [`visible_output.json`](../visible_output.json) | [`docs/locked-changed-input-record.md`](locked-changed-input-record.md)

---

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** Dumont AI Advisor (`Portfolio Intelligence AI`) was built by Elliot Rivera with structured multi-tool AI assistance: **ChatGPT** supported architecture planning, analytical reasoning, implementation prompts, documentation review, and quality assurance; **Google Gemini / Antigravity** implemented modular Python code, UI refinements, and automated test suites; and **Purdue GenAI Studio (`gpt-oss:120b`)** serves as the runtime qualitative SEC 10-K filing analyst and synthesis layer (`ai/corporate_analyst.py`, `ai/portfolio_analyst.py`, `ai/report_generator.py`, guarded by `ai/output_validator.py`). Deterministic Python engines (`core/`) compute all portfolio math and valuations, while Elliot Rivera reviewed outputs, ran manual browser walkthroughs, and made the confirmed final committee decisions.
> 2. **Academic Disclaimer:** This memo is an educational demonstration prepared for FIN 43900 at Purdue University and is **not** investment advice, fiduciary counsel, or an offer to buy or sell securities.

---

## 1. Decision Problem, Intended User, Horizon & Constraints

- **Intended User & Governance Body:** An individual/institutional portfolio analyst (**Elliot Rivera**) presenting a structured multi-asset allocation and system-readiness recommendation to the FIN 439 Investment Committee.
- **Decision Ask (Two-Part Committee Mandate):**
  1. **Portfolio Action:** Should the committee approve the active `$1,000,000` **Balanced Institutional Portfolio (`PI-DEMO-01`)** as currently structured—or evaluate increasing `IREN Limited (IREN)` exposure—over a **5-year investment horizon**?
  2. **System Adoption Action:** Should the committee approve, revise, defer, or reject **Portfolio Intelligence AI** for structured investment-committee decision support?
- **Portfolio Baseline (`PI-DEMO-01`, `as_of = 2026-12-04`):**
  - Capital: `$1,000,000.00` allocated across `SPY` (`50.0%` / `$500,000`), `IEF` (`25.0%` / `$250,000`), `AAPL` (`10.0%` / `$100,000`), `IREN` (`5.0%` / `$50,000`), and `CASH` (`10.0%` / `$100,000`).
  - IPS Preset (`Custom Balanced Portfolio`): minimum reserve floor `>= 3.0%` (cash + Treasuries), 5-day liquidity floor `>= 90.0%`, direct single-issuer ceiling `<= 8.0%`, ETF look-through audit (`<= 8.0%` if available), net expected return objective `>= 6.50%`, and downside scenario alert limit `<= 10.0%`.
- **Edition A / Edition B Boundary (Course Rulings `2026-10-14` & `2026-11-10`):**
  - Per official FIN 439 rules documented in [`docs/edition-a-baseline.md`](edition-a-baseline.md), the Capstone has no submitted Edition A AI-off checkpoint. Personal pre-capstone baselines come from Project 1 (`IREN-research@069b01b`) and Project 2 (`Project-2@6d7c931`), while the **Locked Changed-Input Record** ([`docs/locked-changed-input-record.md`](locked-changed-input-record.md)) preserves Elliot's strictly AI-off human prediction prior to execution (`9d5c495`).

---

## 2. Data Sources & Financial Methodology Summary

- **Point-in-Time Alignment (`<= 2026-12-04`):** See [`docs/data-provenance.md`](data-provenance.md). Common 12-ticker window spans `2021-11-17` to `2026-12-04` (`60` complete monthly returns through `2026-11-30`).
- **Macro Anchors (ALFRED Vintage `2026-12-04`):** 10-Year Treasury `DGS10 = 5.08%`, `FEDFUNDS = 3.88%`, `CPIAUCSL = 337.476`.
- **Return & Valuation Separation (Core Discipline):**
  - **Trailing Historical CAGR** (`60m` portfolio CAGR `10.52%`, Sharpe `0.484` vs. `SPY` `11.46%`) is strictly separated from **Forward Modeled CAPM/Yield Net Return** (`8.69%` gross `- 18.48 bps` total fees = `8.50%` net, `$85,019.17` modeled annual gain, `15.03%` annualized volatility, Forward Sharpe `0.308`), **DCF Intrinsic Valuation Gap** (`IREN $8.26/sh` base vs. `$14.48` close = `-42.96%`), and **Valuation-Convergence Stress**.
- **Repaired Conventions vs. Project 1 & Project 2:** Unlevered EBIT tax in FCFF DCF (`corporate_dcf.py`, replacing Project 1 levered-EBT tax and shifting `IREN` base DCF from `$12.12/sh` to `$8.26/sh`), end-to-end 3-statement CapEx propagation, dynamic issuer aggregation replacing hardcoded passes, net-of-fee optimization filtering, and commercial-bank DCF refusal (`JPM`).

---

## 3. Core Analytical & Stress Findings

### A. Active Portfolio (`PI-DEMO-01`) Risk & Compliance Posture
- **Mandatory Non-Compliance:** `PI-DEMO-01` is **`NON-COMPLIANT (1 mandatory rule failure(s))`** on `M6_DIRECT_ISSUER_CAP`: `AAPL` at **`10.00%`** exceeds the **`8.00%`** direct single-stock limit (`+$20,000.00` excess).
- **Hidden Variance Concentration Risk:** Although `IREN` is only **`5.00%`** of portfolio capital (`$50,000`), its `119.84%` monthly annualized volatility drives **`32.42%` of modeled portfolio variance** (distinct from `15.03%` total portfolio annualized volatility; variance shares: `SPY` `47.83%`, `IREN` `32.42%`, `AAPL` `12.49%`, `IEF` `7.26%`).
- **Transaction-Cost Implications on `AAPL`:** While pre-fee `AAPL` excess above `8.00%` is `$20,000.00`, selling `$20,000` incurs a `$20` transaction fee (`10 bps`) that reduces post-trade total portfolio value to `$999,980.00`, leaving direct `AAPL` weight at **`8.0002% > 8.00%`** (`M6 FAIL`). Any corrective reduction must therefore be verified in the deterministic trade simulator *with transaction costs and denominator shrinkage* before execution.
- **ETF Look-Through Audit:** `M7_LOOKTHROUGH_ISSUER` is explicitly **`UNAVAILABLE`** (`SPY` and `IEF` underlying weights are not supplied).
- **Simulated Addition (`BUY $50,000 IREN` from `CASH`):** Modeled net expected return rises `+1.06 pp` (`8.50%` $\rightarrow$ `9.56%`), **yet** annualized volatility jumps `+5.19 pp` (`15.03%` $\rightarrow$ `20.22%`), Forward Sharpe deteriorates (`0.308` $\rightarrow$ `0.281`), 1-year 95% parametric VaR worsens `+7.48 pp` (`16.22%` $\rightarrow$ `23.70%`), and `IREN` joins `AAPL` in breaching the `8.00%` issuer ceiling (`10.00%`, `+$20,004` excess).
- **Committee Demo Cross-Component Contradiction (`core/committee_demo.py`):** Even on a `6.0%` (`$60,000`) `IREN` allocation that satisfies an `8.0%` direct issuer cap and lifts expected net return (`7.55%` $\rightarrow$ `8.48%`), portfolio volatility breaches a `13.0%` cap (`11.64%` $\rightarrow$ `16.00%`) and `IREN` Bear operating stress produces a **`-5.96%` (`-$59,544.20`)** portfolio loss from `IREN` alone (`-99.24%` stock shock to `$0.11/sh`).

### B. Corporate Valuation & Locked Changed-Input Record Findings
- **Baseline `IREN` Valuation (`as_of = 2026-12-04`):** Actual market close **`$14.48/sh`** vs. base FCFF DCF **`$8.26/sh`** (`-42.96%` downside gap; Bull **`$21.27/sh`**, Bear **`$0.11/sh`**). Over `100%` of baseline enterprise value (`$5,194.79M`) comes from terminal value (`HIGH_TV_DEPENDENCE_GT_100PCT`).
- **Official Locked Changed-Input Experiment (`9d5c495` $\rightarrow$ Executed Step 2):**
  - Applying `IREN` cash gross margin `64%` (`-6 pp`), revenue growth `-8 pp/yr` (`[92%, 42%, 22%, 7%, 2%]`), CapEx `1.10x` (`$6,930.00M` 5-yr total vs. `$6,300.00M` baseline), `DGS10 +75 bps`, and `-6%` equity shock maintains `<= 1.82e-12M` 3-statement balance-sheet balance **but** drains ending cash to **`$282.66M` in FY2031E**, breaching the `$500.00M` minimum liquidity floor.
  - The model issues a hard **`MODEL REFUSAL (IREN): Cash $282.66M < min floor $500.00M in FY2031E`**, and the cross-component bridge propagates `portfolio_scenario_status = UNAVAILABLE` and `O3_SCENARIO_LOSS = UNAVAILABLE` rather than inventing partial losses.
  - This empirical result confirms and sharpens Elliot's AI-off human judgment to **wait/defer portfolio approval**: `IREN` does not merely face lower cash flows under simultaneous CapEx overrun and margin/growth compression—it faces an explicit liquidity-floor breach.

---

## 4. Two-Part Committee Recommendation *(Confirmed Final Academic Decisions & Governance Separation)*

### Part 1 — Portfolio Investment Readiness (`PI-DEMO-01`)
Portfolio investment readiness (**DEFER APPROVAL**) is strictly separated from analytical system readiness (`CONDITIONAL APPROVAL`). Even an accurate decision system must refuse to endorse a non-compliant portfolio.

- **Confirmed Human Committee Portfolio Decisions (Elliot Rivera):**
  1. **Current Portfolio (`PI-DEMO-01`): `DEFER APPROVAL`.** The `$1,000,000` portfolio cannot be approved while mandatory single-issuer rule `M6_DIRECT_ISSUER_CAP` fails (`AAPL` `10.00% > 8.00%`), ETF look-through (`M7_LOOKTHROUGH_ISSUER`) remains `UNAVAILABLE`, and the locked `IREN` downside stress test produces `UNAVAILABLE` (`O3_SCENARIO_LOSS`) due to the FY2031E `$500.0M` minimum-cash modeling refusal.
  2. **Apple (`AAPL`): `REDUCE` exposure, subject to a fee-adjusted trade simulation that satisfies the `8%` direct single-issuer ceiling.** *(No exact corrective dollar trade is recommended prior to simulating fee-adjusted post-trade weight, since a naive `$20,000` sale leaves `8.0002% > 8.00%` after `$20` transaction fees; no hypothetical trade has been executed.)*
  3. **IREN Limited (`IREN`): `HOLD` existing exposure (`5.00%` / `$50,000`); do not increase the position.** Increasing `IREN` by `$50,000` degrades Forward Sharpe (`0.308 -> 0.281`), jumps annualized volatility (`15.03% -> 20.22%`), breaches `M6` (`10.00% > 8.00%`), and adds capital to an equity trading `75%` above its `$8.26/sh` base FCFF DCF whose stressed model breaches the `$500.0M` cash modeling floor (`$282.66M` in FY2031E).
- **Measurable Reversal Triggers:** Reconsider portfolio approval (or any `IREN` increase) only when:
  1. A **fee-adjusted trade simulation** reduces direct `AAPL` weight cleanly to `<= 8.00%` (`M6 PASS`) and receives explicit human execution confirmation.
  2. `IREN` capital expenditure discipline or contracted revenue keeps projected FY2027E–FY2031E ending cash `>= $500.0M` under stress and narrows the market-price vs. intrinsic DCF gap (`$14.48` vs. `$8.26/sh`).
  3. Pooled ETF constituent data becomes available for `M7_LOOKTHROUGH_ISSUER`, and cross-component portfolio stress loss (`O3_SCENARIO_LOSS`) is computable and `<= 10.0%`.

### Part 2 — Analytical System Readiness (`Dumont AI Advisor / Portfolio Intelligence AI`)
- **Confirmed Human System Adoption Decision (Elliot Rivera):** **`CONDITIONAL APPROVAL`** **for human-supervised financial decision support—explicitly NOT approved for autonomous investment management or live trade execution.**
- **Supporting Technical & Validation Evidence:**
  - Deterministic engines and UI workflows pass `52/52` automated tests (`run_tests.py`, including clean-clone verification with zero `.env` or raw price CSV caches).
  - Fail-closed behavior holds end-to-end: refuses `JPM` DCF fabrication, propagates FY2031E `IREN` minimum-cash breach (`$282.66M < $500.00M`) cleanly as `UNAVAILABLE`, blocks unconfirmed scenario/trade mutations, rejects simulated `$100k` contribution / unsimulated `$20k` AAPL contradictions (`ai/output_validator.py`), and caught live `gpt-oss:120b` mandate/remediation errors (`Attempt 1 REJECTED -> Attempt 2 VALID`).
- **System Suspension / Reversal Triggers:** Suspend committee reliance on the software if live AI validation failures go unrecovered without deterministic fallback, `2026-12-04` point-in-time data becomes stale relative to an active decision date without refresh, or regulatory look-through reporting becomes mandatory without constituent feeds.
- **Pending Capstone Delivery Steps:** Final manual browser verification on the documentation-freeze commit and recording/uploading the three required presentation videos plus transcripts remain pending for Elliot Rivera.
