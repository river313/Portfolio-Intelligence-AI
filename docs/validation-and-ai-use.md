# Validation, Sensitivity, Reproducibility & AI Use Dossier

**Author / Lead Analyst:** Elliot Rivera  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Common Data Cutoff:** `2026-12-04`  
**Frozen Application Tag:** [`phase3-freeze-6b396e1`](https://github.com/river313/Portfolio-Intelligence-AI/tree/phase3-freeze-6b396e1) (`6b396e1`, plus clean-clone PDF fix `2a037b7`)  
**Evidence Files:** [`visible_output.json`](../visible_output.json) | [`docs/locked-changed-input-record.md`](locked-changed-input-record.md)

---

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** Developed through a documented multi-tool AI workflow directed by Elliot Rivera: **ChatGPT** assisted with architecture planning, analytical reasoning, implementation prompts, documentation review, and quality assurance; **Google Gemini / Antigravity** assisted with repository auditing, modular software implementation, debugging, and automated test execution; and **Purdue GenAI Studio (`https://genai.rcac.purdue.edu/api`, model `gpt-oss:120b`)** powers live runtime qualitative SEC disclosure analysis, portfolio briefings, trade review, stress commentary, critical review, natural-language Q&A, and executive report synthesis. Every AI output passes through deterministic financial engines (`core/`) and programmatic validators (`ai/output_validator.py`). Elliot Rivera oversaw project scope, performed manual browser walkthroughs, verified key assumptions, and made the confirmed final committee decisions.
> 2. **Academic Disclaimer:** Educational demonstration for FIN 43900 at Purdue University; not investment advice or a solicitation.

*(Test-Count Provenance Note: Historical checkpoints are preserved chronologically across sections — `41/41` at `phase3-freeze-6b396e1`/`2a037b7`, `43/43` at final audit `133003f`, `46/46` at AI-first upgrade, `50/50` at Dumont two-state upgrade `03aa073`, and **`52/52`** at final release `6d55469` + documentation freeze.)*

---

## 1. Automated Verification Summary & Clean-Clone Cold Run

- **Master Offline Test Suite ([`run_tests.py`](../run_tests.py)):**
  - **Local Frozen Baseline (`phase3-freeze-6b396e1`):** `41/41` tests passed (`9.413s`).
  - **Clean GitHub Clone Discovery & Resolution (`2a037b7`):** Initial clean-clone test at `6b396e1` exposed a genuine dependency omission in [`requirements.txt`](../requirements.txt): `test_formatting_and_pdf_generation` failed (`40/41` passed, `1` failed) because `build_executive_report_pdf()` in [`ui/formatting.py`](../ui/formatting.py) imports `reportlab`, which existed in the local Python environment (`5.0.1`) but was missing from `requirements.txt`. Adding `reportlab>=4.0.0` in commit `2a037b7` fixed cold-clone PDF generation.
  - **Post-Fix Clean-Clone Cold Run (`https://github.com/river313/Portfolio-Intelligence-AI.git @ 2a037b7`, brand-new `venv`, zero `.env`, zero `data/cache/prices/`):**
    - `pip install -r requirements.txt`: `0` errors (`reportlab-5.1.3` installed)
    - `run_tests.py`: **`41/41` tests passed in `12.801s` (`OK`)**
    - `scripts/demo_phase2b.py`: exit `0` (verified snapshot fallback with `MaxDD=None%`)
    - `AppTest.from_file('app.py').run()`: **`OK` (`exceptions=0`)**
    - `streamlit run app.py --server.port 8599 --server.headless true`: `/_stcore/health` returned **`200:ok`** and `/` returned **`200`**
- **Credential & Licensing Scope Distinction:**
  - **Offline (`41/41` tests + CLI demo + Manual Protocol `app.py`):** Runs with zero API keys or external data network (`tests/test_ai_architecture.py` and `tests/test_ui_phase3.py` use `_mock_transport`).
  - **Live AI Mode:** Requires local `.env` (`GENAI_API_KEY`) for Purdue GenAI Studio (`20 req/min` client throttle).
  - **Raw Price Refresh:** [`scripts/fetch_all_data.py`](../scripts/fetch_all_data.py) requires network to repopulate gitignored Yahoo Finance CSVs in `data/cache/prices/`.

---

## 2. Independent Known-Answer & Mathematical Checks

Implemented and verified in [`tests/test_independent_known_answers.py`](../tests/test_independent_known_answers.py) and [`tests/test_phase2a_data.py`](../tests/test_phase2a_data.py):

1. **Synthetic FCFF DCF Hand Calculation (`test_synthetic_fcff_dcf_hand_calculation`):**
   - Inputs: `FCFF = [10, 11, 12, 13, 14]`, `WACC = 10%`, `g = 2%`, `Cash = 20`, `Debt = 50`, `Shares = 10`.
   - Hand-derived values (`PV_explicit = 10/1.1 + 11/1.1^2 + 12/1.1^3 + 13/1.1^4 + 14/1.1^5`, `TV5 = 14*1.02/(0.10-0.02) = 178.50`, `PV_TV = 178.50/1.1^5 = 110.8344...`) matched `calculate_fcff_dcf()` to `$0.01`.
2. **Legacy Project 1 & Project 2 Repair Benchmarks (`test_project2_legacy_gross_and_repaired_net_optimizer_benchmarks`, `test_iren_and_aapl_capex_and_operating_propagation_and_bs_articulation`):**
   - `IREN` unlevered EBIT-tax FCFF DCF (`$8.26/sh`) vs. Project 1 levered-EBT FCFF DCF (`$12.12/sh`); all 5 projected years maintain balance-sheet gap `<= $0.01M`; CapEx shocks propagate end-to-end through PP&E, D&A, NOLs, cash, and DCF per share.
   - `ALFRED` `DGS10` vintage check: `2026-10-05` $\rightarrow$ `2026-10-02 = 5.28%` exact match (`2026-12-04` $\rightarrow$ `2026-12-03 = 5.08%`).
   - Synthetic covariance cash-exclusion (`test_synthetic_covariance_and_cash_handling`), parametric 95% downside VaR (`test_downside_var_independent_math`), and PSD eigenvalues (`min_eig >= -1e-6` on the `12 x 12` 60-month return correlation matrix).
3. **PI-DEMO-01 Independent Sanity Arithmetic (`$1,000,000` Balanced Portfolio):**
   - `Net Expected Return` = `8.69%` gross `- 0.1848%` (`18.48 bps` total fees) `= 8.50%` (`$85,019.17` modeled annual gain).
   - `Forward Sharpe` = `(8.5019% - 3.88% FEDFUNDS) / 15.03% vol ≈ 0.308` (`0.3075` unrounded).

---

## 3. Sensitivity, Robustness & Cross-Component Failure Tests

### A. One-at-a-Time `IREN` DCF Sensitivity ([`core/corporate_dcf.py`](../core/corporate_dcf.py))

Baseline FCFF DCF = **`$8.26/share`** (`WACC = 10.0%`, `g = 2.5%`, `gm = 70.0%`, `capex = 1.00x`, market close `$14.48`):

| Driver | Low Case (`$/sh`) | High Case (`$/sh`) | Span (`$/sh`) | Highest-Risk Implication |
|---|---:|---:|---:|---|
| **WACC ($\pm 200\text{ bps}$: 12% vs. 8%)** | `$2.85` | `$17.83` | `$14.98` | Terminal value `>100%` of EV creates extreme discount-rate leverage. |
| **Revenue Growth ($\pm 5\text{ pp/yr}$)** | `$2.24` | `$15.95` | `$13.71` | Slowing top-line ramp rapidly erodes operating leverage. |
| **CapEx Multiplier ($1.20\text{x}$ vs. $0.80\text{x}$)** | `$3.54` | `$12.98` | `$9.44` | Front-loaded `$6.3B` base CapEx makes valuation highly capital-intensive. |
| **WACC ($\pm 100\text{ bps}$: 11% vs. 9%)** | `$5.22` | `$12.28` | `$7.06` | Even a 100 bps rate shift swings intrinsic equity value by 85% of base. |
| **Cash Gross Margin ($\pm 5\text{ pp}$: 65% vs. 75%)** | `$5.96` | `$10.76` | `$4.80` | Pricing or power-cost compression directly squeezes cash buffers. |

### B. Cross-Component Contradiction & Shared-Input Failure Evidence
Verified in [`tests/test_core_engines.py`](../tests/test_core_engines.py) and re-executed in Phase 4C (`visible_output.json`):
1. **Return-vs-Risk & Mandate Contradiction (`run_committee_demonstration()`):** Buying `$60,000` (`6.0%`) of `IREN` funded by `SPY` passes the `8.0%` direct issuer cap (`M6 = 6.00% PASS`) and raises expected net return (`+0.93 pp`, `7.55%` $\rightarrow$ `8.48%`), **yet** breaches the `13.0%` volatility objective (`+4.36 pp`, `11.64%` $\rightarrow$ `16.00% FAIL`), drops Sharpe (`-0.028`), and produces a `-$59,544.20` (`-5.96%`) portfolio stress loss (`IREN -99.24%` to `$0.11/sh`).
2. **Trade Addition Contradiction on Active `PI-DEMO-01` (`BUY $50,000 IREN` from `CASH`):** Raises modeled net return `+1.06 pp` (`8.50%` $\rightarrow$ `9.56%`) while hiking volatility `+5.19 pp` (`15.03%` $\rightarrow$ `20.22%`), cutting Sharpe `-0.027`, raising 95% VaR `+7.48 pp` (`16.22%` $\rightarrow$ `23.70%`), and creating a second mandatory `M6` violation (`IREN 10.00% > 8.00%`).
3. **Commercial Bank DCF Refusal Propagation (`JPM`):** Holding `50% JPM` triggers `REFUSED (Unsupported Financial Institution)` in `corporate_dcf.py`, propagating `portfolio_scenario_status = "UNAVAILABLE"` and `O3_SCENARIO_LOSS = "UNAVAILABLE"` rather than `0%` loss.
4. **Modeling Minimum-Cash Constraint Propagation (`IREN 1.15x` Bear):** `Cash $402.58M < min floor $500.00M in FY2031E` (`min_cash = 500.0` modeling constraint in `core/corporate_dcf.py`, not an external contractual covenant) propagates `portfolio_scenario_status = "UNAVAILABLE"`.
5. **Bond Duration Rate Shock (`test_rate_shock_distinguishes_bond_duration_price_loss`):** `+100 bps` `DGS10` shock applies immediate duration price loss on `IEF` (`<-$3,000` on `$50,000` `IEF`) rather than mixing yield income with capital loss.

---

## 4. Official Locked Changed-Input Record Summary

Full verbatim prediction and post-run reconciliation are preserved in [`docs/locked-changed-input-record.md`](locked-changed-input-record.md):
- **Prediction Locked & Pushed Before Execution:** Commit [`9d5c495`](https://github.com/river313/Portfolio-Intelligence-AI/commit/9d5c495b5f903eae48e37fe54f192bd98d8a651b) (`2026-12-08T17:39:36-05:00`), [`docs/locked-changed-input-record.md @ 9d5c495`](https://github.com/river313/Portfolio-Intelligence-AI/blob/9d5c495b5f903eae48e37fe54f192bd98d8a651b/docs/locked-changed-input-record.md).
- **Locked Changed Inputs:** `gross_margin_override = 0.64`, `revenue_growth_shift_pp = -0.08`, `capex_multiplier = 1.10`, `dgs10_shift_bps = +75`, `equity_market_shock_pct = -0.06`.
- **Actual Deterministic Outcome:**
  - `IREN` 3-statement model balanced cleanly (`gap <= 1.82e-12M`), **but** cumulative CapEx (`$6,930.00M`) and FY27–28E EBIT losses drained FY2031E cash to **`$282.66M` (`< $500.00M` modeling floor)**, raising `MODEL REFUSAL (IREN): Cash $282.66M < min floor $500.00M in FY2031E.`
  - Cross-component bridge propagated `portfolio_scenario_status = "UNAVAILABLE"`, `portfolio_dollar_impact = null`, `portfolio_pct_impact = null`, and `O3_SCENARIO_LOSS = "UNAVAILABLE"`, leaving `PI-DEMO-01` **`NON-COMPLIANT`** (`AAPL 10.00% > 8.00%`).
- **Post-Experiment Clarification & Variance vs. Volatility Distinction:**
  - Because `calculate_fcff_dcf()` refused cleanly at the `$500.0M` modeling minimum-cash constraint (treated as an internal solvency safeguard unless an external debt covenant is documented), the predicted lower `IREN` valuation, the `<10%` portfolio loss threshold (`O3_SCENARIO_LOSS`), and individual holding losses are all **`Not Evaluable`** quantitatively (neither confirmed nor disproven numerically). However, the defer-approval committee posture was directly strengthened by the observed liquidity-floor refusal and pre-existing `AAPL` mandate failure (`10.00% > 8.00%`). Note also that `IREN`'s `32.42%` risk metric measures **modeled Euler portfolio variance contribution**, which is distinct from `15.03%` total portfolio **annualized volatility**.

---

## 5. Live Purdue GenAI Studio Verification & Documented AI Challenge / Correction

Executed live against `https://genai.rcac.purdue.edu/api` (`model = gpt-oss:120b`) during Phase 4C on `PI-DEMO-01`:

| AI Feature | Mode & Status | Latency (s) | Validator Outcome | Corrective Retry |
|---|---|---:|---|---|
| 1. **AI Portfolio Analyst** | `LIVE_API` / `OK` | `15.033` | `VALID` (`errors=[]`) | Not needed |
| 2. **AI Corporate Research (`IREN`)** + Confirmed Bridge | `LIVE_API` / `OK` | `21.596` | `VALID` (`errors=[]`; verbatim Item 1A quote `"requires access to successive generations of GPUs"`) | Not needed (`30%` GM / `1.20x` CapEx proposal $\rightarrow$ honest `UNAVAILABLE` bridge) |
| 3. **AI Trade Analyst** (`BUY $50k IREN`) | `LIVE_API` / `OK` | `25.089` | `VALID` (`errors=[]`) | `N/A` |
| 4a. **AI Risk & Stress Analyst** (Confirmed Bridge) | `LIVE_API` / `OK` | `13.323` | `VALID` (`errors=[]`) | `N/A` |
| 4b. **AI Risk & Stress Analyst** (Locked Experiment) | `LIVE_API` / `OK` | `11.742` | `VALID` (`errors=[]`, explained `$282.66M < $500.00M` refusal & `UNAVAILABLE`) | `N/A` |
| 5. **AI Critical Reviewer** | `LIVE_API` / `OK` | `15.809` | `VALID` (`errors=[]`, surfaced CAPM vs. DCF & M6/M7 contradictions) | `N/A` |
| 6. **Ask Your Portfolio** | `LIVE_API` / `OK` | `5.708` | `VALID` (`errors=[]`) | Not needed |
| 7. **AI Executive Portfolio Report** | `LIVE_API` / `OK` | `33.804` | **`VALID` after 1 retry** | **Triggered & Recovered (`True`)** |

### Documented Authentic AI Challenge, Rejection & Correction Cases

1. **Natural Production Failure Caught Live (`AI Executive Portfolio Report` — `gpt-oss:120b`):**
   - **Original Attempt 1 Output Defect:** On the live Phase 4C Executive Report call (`PI-DEMO-01`), `gpt-oss:120b` generated narrative text asserting the portfolio was **`"fully compliant"`** despite `mandate["mandatory_compliant"] = False` (`AAPL 10.00% > 8.00%` failing `M6_DIRECT_ISSUER_CAP`).
   - **Validator Rejection (`ai/output_validator.py`):** Rejected Attempt 1 with error: `"Contradiction with mandatory mandate failure: AI claimed 'fully compliant'."`.
   - **Corrective Retry & Final Outcome (`run_with_bounded_correction` in `ai/portfolio_analyst.py`):** Fed the exact rejection reason back to `gpt-oss:120b` (retry `1/1`). Attempt 2 corrected the contradiction, accurately reporting **`NON-COMPLIANT – Mandatory rule M6 failed`**, and passed `VALID` (`latency = 33.804s` total).
2. **Adversarial Live `JPM` DCF Fabrication Test (`ai/client.py` + `ai/output_validator.py`):**
   - **Original Unguarded Prompt Test:** Prompting `gpt-oss:120b` directly for a 5-year industrial FCFF DCF JSON for commercial bank `JPM` caused the model to fabricate numbers (`$300`, `$500`, `$200`, `150%`, `45%`, `43%`, `2.5%`, `21%`, `7.5%`) and an invalid `JPM` DCF scenario.
   - **Validator Rejection vs. Guarded Outcome:** `validate_ai_response()` returned **`REJECTED`** with 14 errors (`"Unverified numerical claim ... not grounded in engine outputs"`, `"Invalid scenario proposal: JPM does not have a supported DCF model."`). Running the production guarded workflow `generate_corporate_research("JPM", portfolio=portfolio)` respected `JPM` DCF refusal cleanly (`VALID`, `errors=[]`).

---

## 6. Open Limitations & Action Drivers

1. **ETF Look-Through (`M7_LOOKTHROUGH_ISSUER`):** Constituent weights remain `UNAVAILABLE`; committee cannot verify total economic exposure to `AAPL` inside `SPY` without external ETF holdings data.
2. **High `IREN` Terminal-Value & Minimum-Cash Sensitivity:** Over `100%` of base EV rests on terminal value, and severe growth/CapEx shocks violate the `$500.0M` minimum-cash modeling constraint in `core/corporate_dcf.py`.
3. **Automated Tests vs. Elliot's Verified Manual Browser Walkthroughs (No Fabricated Checks):**
   - **Automated & Scripted Verification:** Executed cleanly via `python run_tests.py` (`52/52` offline suite including `AppTest` UI simulations with mocked AI) plus standalone live `gpt-oss:120b` scripts (`verify_fixes.py`, `verify_pdf.py`).
   - **Elliot's Actual Observed Manual Chrome Walkthroughs:** Elliot personally verified (i) Phase 2C Portfolio Analyst live output (`e8c0aef`), (ii) Phase 3 dark-theme layout audit (`7a9ff5e`), (iii) Phase 3C `Generate Analysis` & `Generate Executive Portfolio Report` buttons (`11843ee`), and (iv) the Dumont AI Advisor & 5-page Executive PDF walkthrough (`03aa073`), where he caught the `$100k` contribution AI contradictions (`AAPL 10%`, liquidity copy), unsimulated `$20,000` AAPL sell recommendation, and PDF typography/chart defects corrected in `6d55469`. Final interactive browser review of the `6d55469`/documentation-freeze build and capstone video capture remain pending Elliot's execution.

---

## 7. Final Release Audit & Independent Verification (`2026-12-10`)

Before final submission, an independent mathematical, UI, live-AI, and documentation audit verified all calculations against raw source snapshots and surfaced four concrete bugs that were fixed and regression-tested (`43/43` automated tests passing) without modifying any historical Locked Changed-Input Record predictions or engine conventions:

1. **UI Revenue Growth Shift Unit Conversion (`ui/pages/decision_lab.py`, `ui/pages/research.py`, `ui/pages/risk_center.py`):**
   - *Defect:* The `Revenue Growth Shift (pp)` widget accepted percentage points (e.g., `-5.0` for `-5 pp`) but passed the raw value without `/ 100.0` into decimal engine inputs (`revenue_growth_shift_pp` / `revenue_growth_shift`), amplifying UI growth shocks by `100x` (`-500%` clamped to `-50%`).
   - *Fix & Verification:* Converted `float(rev_shift) / 100.0` consistently with margin and WACC inputs; verified Decision Lab stress `-5.0 pp` matches decimal `-0.05` (`IREN` Bear `$0.11/sh`). *(Note: did not affect the Locked Changed-Input Record, which passed `-0.08` directly in Python.)*
2. **Corrective Single-Issuer Precision (`core/mandate_engine.py`):**
   - *Defect:* `evaluate_mandate()` read 2-decimal rounded `max_direct_issuer_pct`, causing `SELL $20,000 AAPL` on `PI-DEMO-01` (leaving `$80,000 / $999,980 = 8.0002% > 8.00%` due to the `$20` transaction cost) to round to `8.00` and falsely pass `M6_DIRECT_ISSUER_CAP`.
   - *Fix & Verification:* Updated `M6` to evaluate exact unrounded direct issuer exposure (`$80,000 / $999,980 = 8.0002%` now properly reports `FAIL`, while `$20,010` sell reports `PASS`), verified by `test_corrective_sell_accounts_for_transaction_costs_and_unrounded_weight`.
3. **Bounded `1/1` Corrective Retry Parity (`ai/trade_analyst.py`, `ai/risk_analyst.py`):**
   - *Defect:* During the `2026-12-10` live `gpt-oss:120b` retest, `AI Risk & Stress Analyst` emitted an unverified `'$40,000'` example and remained single-shot `REJECTED` because `generate_trade_analysis`, `generate_stress_analysis`, and `generate_critical_review` lacked `run_with_bounded_correction()`.
   - *Fix & Verification:* Routed Features 3, 4, and 5 through `run_with_bounded_correction()` without weakening validation; post-fix live retest on `gpt-oss:120b` passed `LIVE_API` + `VALID` (`8.905s`).
4. **Submission Manifest GitHub Link Format (`project-submission-manifest.csv`):**
   - Updated every repository artifact's `location_or_url` from a local relative path to a full permanent GitHub URL (`https://github.com/river313/Portfolio-Intelligence-AI/...`) per the official capstone instructions, keeping Videos 1–3 and Transcripts 1–3 marked `Pending`.
   - Trade simulation audit test scope clarification: verified `9` independent trade scenarios (`4` valid trades + `5` invalid boundary refusals).

---

## 8. Final AI-First UX Upgrade, Cash-Flow Sensitivity & Market Intelligence (`2026-12-10`)

Implemented and independently verified before capstone video recording while preserving `docs/locked-changed-input-record.md` and `2026-12-04` point-in-time calculations:

1. **AI-First Workspace & Bounded Intent Router (`ai/workflow_router.py`, `ui/pages/ai_workspace.py`):**
   - Added conversational NL routing and inline confirmation cards for `WITHDRAWAL_SIM`, `CONTRIBUTION_SIM`, `TRADE_SIMULATION`, `STRESS_SIM`, `CORPORATE_AND_PORTFOLIO`, `EXECUTIVE_REPORT`, `COMPREHENSIVE_PORTFOLIO`, and `SIMPLE_QA`.
   - Verified ambiguous prompts (e.g., `"What happens if I withdraw $250,000?"`) request funding clarification rather than guessing.
2. **External Cash-Flow & Withdrawal Sensitivity Engine (`core/trade_simulator.py`, `ui/cashflow_panel.py`):**
   - Verified `$250,000` `WITHDRAWAL` reconciliation on `PI-DEMO-01`:
     - `PROPORTIONAL`: post-value `$749,774.80`, tx cost `$225.20`, cash `$74,977.48`, expected net return `8.50%`, annual dollar gain `$63,745.23`, volatility `15.03%`, 95% VaR `$121,613.47` (`weights_invariant=True`, exact reconciliation error `< $0.01`).
     - `CASH_FIRST`: post-value `$749,849.85`, tx cost `$150.15`, cash `$0.00`, expected net return `9.03%`, annual dollar gain `$67,685.75`, volatility `16.70%`, 95% VaR `$138,272.31`, intensifying `M6` `AAPL` breach from `10.00%` to `11.11%`.
     - `SELECTED` (`$100k CASH + $150k SPY`): post-value `$749,849.85`, tx cost `$150.15`, cash `$0.00`, expected net return `8.95%`, annual gain `$67,146.82`, volatility `17.20%`, 95% VaR `$145,020.96`.
   - Verified `$100,000` `CONTRIBUTION` (`CASH` -> `$1,100,000.00` value, `8.07%` net return, `13.66%` vol; `PROPORTIONAL` -> `$1,099,910.08`, `$89.92` tx fee, `8.50%` net return) and multi-tier sensitivity (`$50k–$500k`).
3. **Brokerage `My Portfolio`, Independent FCFE Gap & Isolated Market Intelligence (`ui/pages/portfolio.py`, `ui/pages/research.py`, `core/market_intel.py`):**
   - Upgraded `My Portfolio` hero summary, donut + risk-vs-weight charts, before/after simulation comparison, and Beginner/Professional AI mode.
   - Separated FCFE intrinsic gap (`fcfe_upside_downside_pct`: `IREN -136.67%` on `-$5.31/sh`, `AAPL -51.51%` on `$167.72/sh`) from FCFF gap (`IREN -42.96%`, `AAPL -47.59%`).
   - Added isolated Yahoo Finance quote/news links, SEC EDGAR links, optional `yfinance` headline check (graceful `UNAVAILABLE` fallback when offline), and `analyze_external_headline`.
4. **Post-Upgrade Live AI & Automated Verification (`2026-12-10`):**
   - Full offline suite: `46/46` passing (`run_tests.py`).
   - Live Purdue `gpt-oss:120b`: `explain_cash_flow_impact` (`7.988s`, `VALID`), `answer_portfolio_question` (`5.983s`, `VALID`), and `analyze_external_headline` (`5.918s`, `VALID`) all succeeded cleanly without errors.
   - Interactive `AppTest`: verified initial landing, `$250k` clarification, proportional/cash-first recalculations, and error-free navigation across all `5+2` sections (`My Portfolio`, `Investment Research` on `AAPL`/`SPY`, `Decision Lab` `Withdrawals & Cash Flows`, `Reports`, `Methodology & Validation`, `Settings`).


---

## 9. Dumont AI Advisor Two-State Upgrade, Caching & Cold-Run Verification (`2026-12-10`)

Rollback checkpoint tag `pre-dumont-upgrade-13af63a` was preserved prior to upgrading the user experience into **Dumont AI Advisor** (*"Intelligence behind every investment decision."*), retaining `Portfolio Intelligence AI` academic provenance, all deterministic engines, and `docs/locked-changed-input-record.md`:

1. **Welcome Entry & Two-State Conversation (`ui/welcome.py`, `ui/pages/ai_workspace.py`, `app.py`):**
   - Added session-gated welcome screen (`Next ->` enters `AI Workspace`, hides sidebar before entry, unobtrusive `Home` returns cleanly).
   - Split `AI Workspace` into State A (`on_click` prompt shortcuts populating `ws_question_box` without auto-execution) and State B (`st.chat_message` thread with 8-section briefings, inline clarification buttons, contextual follow-ups, `New Chat`, and explicit portfolio mutation gates).
2. **Unified Orchestrator, Authentic Fallbacks & Latency (`ai/orchestrator.py`, `ui/cache.py`):**
   - `cached_analyze_portfolio` reduced repeat deterministic evaluation time from **`132.59 ms`** uncached to **`0.496 ms`** cached (`~267x` faster).
   - Live Purdue `gpt-oss:120b` orchestrator runs passed `LIVE_API` + `VALID` (`errs=[]`): `WITHDRAWAL_SIM` `$250k` Proportional (`1.344s` engine / `17.803s` total), `TRADE_SIMULATION` `SELL $50k AAPL` (`0.364s` engine / `21.054s` total), and `CORPORATE_AND_PORTFOLIO` `IREN` (`0.076s` engine / `17.907s` total); identical repeated query hit session AI dedup cache in `1.413s` (`cached=True`).
   - When `GENAI_API_KEY` is absent or the endpoint fails, `ai_status["mode"]` explicitly reports **`DETERMINISTIC_FALLBACK`** (never mislabeled `LIVE_API`).
3. **Genuine Cold-Start Finding (`no .env`, `no data/cache/`):**
   - On an isolated clean copy without gitignored local Yahoo Finance CSVs (`data/cache/`), `PI-DEMO-01` `$250k` proportional withdrawal reconciles identically to `2` decimal places for post-value (`$749,774.80`), transaction cost (`$225.20`), net return (`8.50%`), and volatility (`15.03%`), while annualized expected dollar gain reads **`$63,744.53`** (vs. **`$63,745.23`** with full float64 local CSVs, `$0.70` / `0.0011%` difference from 4-decimal CAPM beta rounding in `price_methodology_audit.json`).
   - Rubric Evidence Matrix added at [`docs/rubric-evidence-matrix.md`](rubric-evidence-matrix.md).


---

## 10. Manual Walkthrough AI Contradiction & PDF Quality Corrections (`2026-12-10`)

During Elliot Rivera's personal browser walkthrough of Dumont AI Advisor and the Executive Portfolio Report PDF, genuine interpretation and formatting defects were surfaced and resolved without modifying the locked `2026-12-04` dataset, financial formulas, or `docs/locked-changed-input-record.md`:

1. **Cash-Flow AI Interpretation Contradictions (`ai/portfolio_analyst.py`, `ai/output_validator.py`, `ai/orchestrator.py`):**
   - *Observed Defect:* Asking `"What if I add $100,000? (Hold in Cash)"` produced correct deterministic math (`$1,100,000` value, `$200,000` cash, `8.07%` net return, `$88,799.17/yr`, `13.66%` vol, Apple diluted to `9.09%`, `$12,000` excess above `8.00%`), yet the LLM narrative claimed Apple stayed at `10%` and `Decision Implications` reused withdrawal wording (`"cash-first exhausts liquidity"`).
   - *Fix & Guardrails:* Passed explicit pre- vs. post-simulation weight maps, post-simulation mandate rules, and `$12,000.00` diluted excess into `explain_cash_flow_impact()`; updated `validate_ai_response("ask_portfolio", ...)` to fail when a `CONTRIBUTION` narrative cites withdrawal/liquidation phrases or pre-simulation stale weights (`remains/stays at 10%`); eliminated duplicate Section D narrative extraction and separated per-operation chart headers (`Before vs. After Contribution`, `Before vs. After Withdrawal`, `Before vs. After Trade`) plus operation-specific `decision_implications`.
   - *Live Verification (`gpt-oss:120b`):* Re-running `"What if I add $100,000? (Hold in Cash)"` returned `LIVE_API` + `VALID` (`5.507s`, `errors=[]`), citing `AAPL 9.09% > 8.0%`, `CASH 18.18% ($200,000.00)`, and zero withdrawal/liquidity contradictions.

2. **Executive Report Unsimulated Remediation & Governance Separation (`ai/prompts.py`, `ai/output_validator.py`, `ui/pages/reports.py`):**
   - *Observed Defect:* Live AI report output recommended selling an exact unsimulated `$20,000` of AAPL (which fails `8.0002% > 8.00%` after fees and denominator shrinkage) and mixed portfolio compliance failure with analytical system readiness.
   - *Fix & Live Proof:* Strengthened `executive_report_prompts` and `validate_ai_response("executive_report", ...)` to reject exact unsimulated `"sell $20,000"` remediation advice when `trade_impact is None` and enforce separation of `(1) Portfolio Investment Readiness & Compliance` (`WAIT / DO NOT APPROVE`) from `(2) Analytical System Readiness` (`APPROVE`). During live verification on Purdue `gpt-oss:120b`, Attempt 1 was genuinely `REJECTED` by the validator (`"Unsimulated remediation recommendation: report advised selling exact $20,000 AAPL without accounting for transaction costs..."`), triggering the bounded retry that recovered cleanly (`Attempt 2 -> LIVE_API + VALID`, `errs=[]`).

3. **PDF Export Reconciliation, Charts & Typography (`ui/formatting.py`, `ui/pages/reports.py`):**
   - Fixed WinAnsi glyph substitutions (`—`, `–`, `→`, `≥` normalized cleanly with zero `\ufffd`/`\u25a0` tofu characters), translated internal developer codes (`M6_DIRECT_ISSUER_CAP` etc.) to plain English, added `CASH` (`10.00%`) and `Total Portfolio (Reconciled)` (`100.00%`) rows via `build_report_holdings_rows()`, embedded pure-ReportLab vector Allocation Donut and Weight-vs-Risk charts, tightened table column sizing/spacing, and verified `4`-page live PDF output (`14,307` bytes) visually and via `pypdf`.
   - Added targeted regression tests in `tests/test_dumont_advisor.py` verifying `$100k` contribution math/copy, mocked validator rejection of contradictory `$100k`/`$20,000` outputs, and extracted `pypdf` PDF reconciliation (`52/52` automated suite tests passing after final edits).


---

## 11. Final Release Clean-Clone Reproducibility Check & Honest Tolerance Fix (`2026-12-10`)

Running a fresh GitHub clone from `1c59ba4` in a brand-new virtual environment (`no .env`, `no data/cache/prices/`) surfaced one genuine regression-test failure that had passed locally:

- **Observed Clean-Clone Failure (`51/52` passed, `1` failed at `1c59ba4`):** `test_cash_contribution_100k_interpretation_and_validator_blocks_contradictions` failed on `expected_annual_dollar_gain` (`$88,798.24` on clean clone vs. `$88,799.17` with local raw Yahoo Finance CSVs, a `$0.93` / `0.00105%` difference caused by the 4-decimal CAPM beta rounding preserved in `data/snapshots/price_methodology_audit.json`).
- **Resolution Without Altering Financial Formulas:** Updated the regression assertion in `tests/test_dumont_advisor.py` to accept both exact full-cache (`$88,799.17`) and snapshot-fallback (`$88,798.24`) values consistently with the `$250k` withdrawal check (`$63,745.23` vs. `$63,744.53`).
- **Post-Fix Clean-Clone Verification (`52/52` passing):** Confirmed clean `pip install -r requirements.txt` (`exit 0`), offline `run_tests.py` (`52/52 OK`), CLI `scripts/demo_phase2b.py` (`exit 0`, reporting `historical_max_drawdown_pct = None` transparently until `scripts/fetch_all_data.py` runs), exact key financial outputs (`IREN $8.26`, `AAPL $181.26`, `JPM dcf_supported=False`), and live Streamlit HTTP health (`/_stcore/health -> 200:ok`, `/ -> 200`).
