# FIN 43900 Capstone Rubric Evidence Matrix

**System:** Dumont AI Advisor (`Portfolio Intelligence AI — Integrated Corporate Valuation and Portfolio Decision Support`)  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Author:** Elliot Rivera  
**Point-in-Time Quantitative Cutoff:** `2026-12-04`  
**Audit Note:** This matrix maps each requirement in the 400-point capstone rubric to exact repository files and verified outputs without self-assigning numeric scores or fabricating unfinished human artifacts.

---

## A. Problem Definition & Decision Usefulness (60 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Intended user & committee ask | `docs/decision-memo.md` (§1), `visible_output.json` (`disclosures`, `baseline_portfolio_pi_demo_01`) | Verified | Academic committee problem preserved cleanly behind Dumont AI Advisor UX |
| Decision horizon & constraints | `docs/decision-memo.md` (§1: 5-yr horizon, `Custom Balanced Portfolio` IPS), `core/mandate_engine.py` | Verified | Dynamically evaluated on active and simulated portfolios |
| Edition A / Edition B boundary | `docs/edition-a-baseline.md`, `docs/locked-changed-input-record.md` (`9d5c495`) | Verified | Course rulings (`2026-10-14`, `2026-11-10`) respected; prior Project 1/2 baselines retained |
| Evidence of real decision impact | `docs/decision-memo.md` (§3–§4), `core/committee_demo.py`, `docs/locked-changed-input-record.md` | Verified | `BUY $50k IREN` degrades Sharpe (`0.308 -> 0.281`); locked stress hits `$282.66M < $500M` cash breach -> sustains **WAIT/DEFER** |

---

## B. Data Integrity & Traceability (60 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Material input sources & cutoffs (`2026-12-04`) | `docs/data-provenance.md`, `core/market_data.py`, `core/universe.py` | Verified | 60 complete monthly returns (`2021-11-30` to `2026-11-30`), ALFRED macro (`DGS10=5.08%`, `FEDFUNDS=3.88%`) |
| Definitions, transformations & exclusions | `docs/data-provenance.md` (§4), `data/snapshots/price_methodology_audit.json`, `core/sec_fundamentals.py` | Verified | Separates unadjusted close vs. adjusted total return; Moody's `BAA` excluded due to copyright |
| Reproducible lineage & licensing/privacy | `.gitignore` (excludes `.env`, `data/cache/`), `scripts/fetch_all_data.py`, `tests/test_phase2a_data.py` | Verified | `test_credential_protection` passes; no credentials or raw CSVs committed |
| External live Yahoo/SEC boundary | `core/market_intel.py`, `ui/pages/research.py`, `ai/orchestrator.py` | Verified | External quote/news links & `yfinance` checks explicitly isolated from `2026-12-04` PIT data |

---

## C. Financial Soundness & Judgment (80 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Conventions, units & 3-statement bridge | `core/corporate_dcf.py`, `tests/test_independent_known_answers.py` | Verified | Unlevered EBIT tax (`IREN $8.26`, `AAPL $181.26`), CapEx propagation, balance-sheet gap `<= $0.01M` |
| Independent FCFF vs. FCFE gaps | `core/models.py` (`fcfe_upside_downside_pct`), `core/corporate_dcf.py`, `ui/pages/research.py` | Verified | `IREN` (`-42.96%` FCFF vs `-136.67%` FCFE on `-$5.31/sh`), `AAPL` (`-47.59%` vs `-51.51%`) |
| Corporate-to-portfolio integration & cash flows | `core/scenario_bridge.py`, `core/trade_simulator.py` (`simulate_trade`, `simulate_cash_flow`), `tests/test_core_engines.py` | Verified | `$250k` proportional withdrawal reconciles cleanly (`$749,774.80`, `$225.20` fee, `8.50%`, `$63,745.23`, `15.03%`) |
| Benchmarks, constraints & refusal logic | `core/portfolio_engine.py`, `core/mandate_engine.py`, `tests/test_core_engines.py` | Verified | `JPM` DCF refused; `AAPL 10.00% > 8.00%` unrounded check passes tx-cost test; `M7` ETF look-through flagged `UNAVAILABLE` |
| Defensible recommendation & reversal triggers | `docs/decision-memo.md` (§4), `ai/orchestrator.py` | Verified | Confirmed human decisions (`DEFER` portfolio, `REDUCE` AAPL via fee-adjusted sim, `HOLD` IREN, `CONDITIONAL APPROVAL` system) + explicit triggers |

---

## D. Technical Execution & Usability (60 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Clean reproduction & dependency docs | `README.md`, `requirements.txt`, `.env.example`, cold-start check | Verified | Reproduces offline in isolated temp checkout without `.env` or `data/cache/` |
| Coherent architecture & Dumont AI Advisor UX | `app.py`, `ui/welcome.py`, `ui/pages/ai_workspace.py`, `ai/orchestrator.py`, `ui/cache.py`, `dev_dashboard.py` | Verified | Welcome screen (`Next ->`, `Home`), State A/B conversation (`New Chat`), inline clarification, preserved `5+2` analytical views |
| Safe errors, credentials & mutation gates | `ai/client.py`, `ui/pages/ai_workspace.py`, `tests/test_ai_architecture.py`, `tests/test_dumont_advisor.py` | Verified | Missing key / API timeout renders `DETERMINISTIC_FALLBACK`; no active portfolio change without explicit checkbox + confirm |

---

## E. Validation, Sensitivity & Reproducibility (100 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Independent known-answer tests | `tests/test_independent_known_answers.py` | Verified | Covers synthetic FCFF DCF, covariance, VaR, Project 2 legacy parity, balance-sheet & bank refusals |
| Locked Changed-Input Record (AI-Off) | `docs/locked-changed-input-record.md` (`9d5c495` committed before execution) | Verified | Preserved verbatim (`$282.66M < $500M` cash breach -> `UNAVAILABLE` / **Not Evaluable** numerically, validates wait stance) |
| Robustness, failure & AI-output checks | `tests/test_ai_architecture.py`, `tests/test_core_engines.py`, `docs/validation-and-ai-use.md` (§5, §7, §8, §10) | Verified | Live `gpt-oss:120b` contradictions & unsimulated `$20k` remediation caught (`Attempt 1 REJECTED -> Attempt 2 VALID`); live Dumont turns `VALID` |
| End-to-end UI, shortcut & follow-up regression tests | `tests/test_ui_phase3.py`, `tests/test_apptest_shortcuts.py`, `tests/test_dumont_advisor.py` | Verified | Full suite passes `52/52` including genuine `AppTest` welcome, shortcut, clarification, follow-up, multi-page navigation, contradiction & PDF checks |
| Cold-run & performance evidence | Isolated `run_tests.py` run without `.env`/`data/cache/`; `ui/cache.py` benchmark | Verified | `cached_analyze_portfolio` reduced analytics latency (`132.59 ms -> 0.496 ms`); session AI dedup prevented redundant live call |

---

## F. Professional Communication (40 points)

| Requirement | Exact Repository Evidence | Status | Remaining Gaps / Notes |
|---|---|---|---|
| Decision Memo, README, Manifest, Validation Dossier, Launch Post | `docs/decision-memo.md`, `README.md`, `project-submission-manifest.csv`, `docs/validation-and-ai-use.md`, `docs/launch-post.md` | Verified | All written deliverables updated, aligned with official checklist (`PENDING` transcripts/videos), and cross-linked to GitHub |
| Three Distinct Presentation Videos & Transcripts | `project-submission-manifest.csv` rows 8–13 (`PENDING — Stop Before Video Production`) | **Pending Human Action** | Video 1 (`<= 6:00`), Video 2 (`<= 10:00`), Video 3 (`<= 8:00`) + `docs/transcript-video-1..3.txt` must be recorded and uploaded by Elliot |
| Final Chrome Review & AI-Off Flag Check | `docs/validation-and-ai-use.md` (§6), `docs/locked-changed-input-record.md` (§5) | **Pending Human Action** | Final Chrome walkthrough of latest release, verification of Section 3 AI-off declaration, and Brightspace submission remain pending for Elliot |
