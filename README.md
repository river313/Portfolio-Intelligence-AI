# Dumont AI Advisor — Portfolio Intelligence AI (FIN 43900 Capstone)

**Student / Lead Analyst:** Elliot Rivera  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Product Identity:** **Dumont AI Advisor** (*"Intelligence behind every investment decision."*)  
**Academic Project Identity:** **Portfolio Intelligence AI — Integrated Corporate Valuation and Portfolio Decision Support**  
**Common Analysis Cutoff:** `2026-12-04`  
**Repository URL:** https://github.com/river313/Portfolio-Intelligence-AI  
**Frozen Engine Baseline Tag:** [`phase3-freeze-6b396e1`](https://github.com/river313/Portfolio-Intelligence-AI/tree/phase3-freeze-6b396e1) (`6b396e1`) | Rollback Tag: [`pre-dumont-upgrade-13af63a`](https://github.com/river313/Portfolio-Intelligence-AI/tree/pre-dumont-upgrade-13af63a)  
**Locked Prediction Commit:** [`9d5c495`](https://github.com/river313/Portfolio-Intelligence-AI/commit/9d5c495b5f903eae48e37fe54f192bd98d8a651b) (`2026-12-08T17:39:36-05:00`)

---

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** This capstone system was developed through a documented multi-tool AI-assisted workflow directed by Elliot Rivera: **ChatGPT** assisted with architecture planning, analytical reasoning, implementation prompts, documentation review, and quality assurance; **Google Gemini / Antigravity** assisted with repository auditing, modular software implementation, debugging, and automated test construction; and **Purdue GenAI Studio (`https://genai.rcac.purdue.edu/api`, model `gpt-oss:120b`)** powers live runtime qualitative SEC 10-K risk extraction, portfolio briefings, trade interpretation, risk/stress narratives, critical reviews, natural-language Q&A, and executive report generation. Every runtime AI response passes through deterministic financial engines (`core/`) and programmatic output validators (`ai/output_validator.py`). Elliot Rivera set the project direction, reviewed outputs in manual browser walkthroughs, verified assumptions, and made the confirmed final committee decisions.
> 2. **Academic Disclaimer:** This platform and its outputs constitute an educational capstone demonstration for FIN 43900 at Purdue University and do not constitute investment advice, fiduciary counsel, or a solicitation to buy or sell any security.

---

## 1. Purpose, Architecture & Project 1 / Project 2 Integration

**Dumont AI Advisor** (`Portfolio Intelligence AI — Integrated Corporate Valuation and Portfolio Decision Support`) unifies two previously separate FIN 439 systems—**`IREN-research`** (*IREN Limited (NASDAQ: IREN) — Corporate Finance Valuation & Decision System*) and **`Project-2`** (*Meridian Foundation Reserve — Investment Management Application*)—into a single fail-closed financial decision platform (`app.py`):

- **Deterministic Financial Core (`core/`):**
  - [`core/models.py`](core/models.py) & [`core/universe.py`](core/universe.py) — Canonical dataclasses and `12`-security capability matrix (`6` equities: `IREN`, `AAPL`, `NVDA`, `MSFT`, `COST`, `JPM`; `6` ETFs: `SPY`, `QQQ`, `ACWI`, `BIL`, `IEF`, `LQD`; plus `CASH`, `13` total universe entries), enforcing `JPM` commercial-bank FCFF DCF refusal.
  - [`core/market_data.py`](core/market_data.py) — Strict separation of actual unadjusted closing prices vs. total-return series, plus ALFRED/FRED point-in-time macro series (`DGS10 = 5.08%`, `FEDFUNDS = 3.88%`, `CPIAUCSL = 337.476` as of `2026-12-04`).
  - [`core/sec_fundamentals.py`](core/sec_fundamentals.py) — 5-year audited SEC EDGAR XBRL metrics and Graham/Buffett/Burry screens with commercial-bank ratio exclusions for `JPM`.
  - [`core/corporate_dcf.py`](core/corporate_dcf.py) — Repaired 3-statement FCFF DCF (`IREN`, `AAPL`) using unlevered EBIT taxes, end-to-end CapEx propagation, 5-year balance-sheet articulation checks (`gap <= $0.01M`), a `$500.0M` minimum-cash modeling constraint (`IREN`), and multi-driver sensitivity analysis.
  - [`core/portfolio_engine.py`](core/portfolio_engine.py) & [`core/mandate_engine.py`](core/mandate_engine.py) — Covariance-driven portfolio risk decomposition (`15.03%` annualized volatility and `32.42%` IREN modeled variance contribution on baseline `PI-DEMO-01`), CAPM/yield forward estimates (`8.50%` net / `0.308` Forward Sharpe), configurable IPS presets, dynamic direct-issuer checks (`AAPL 10.00% > 8.00%`), and explicit `UNAVAILABLE` labeling for ETF look-through (`M7_LOOKTHROUGH_ISSUER`).
  - [`core/trade_simulator.py`](core/trade_simulator.py) — What-if trade engine (`BUY`, `INCREASE`, `REDUCE`, `SELL`, `REBALANCE`) and external cash-flow / sensitivity simulator (`WITHDRAWAL` via `PROPORTIONAL`, `CASH_FIRST`, or `SELECTED`, plus `CONTRIBUTION` and multi-tier `$50k–$500k` sensitivity) with exact double-entry reconciliation.
  - [`core/market_intel.py`](core/market_intel.py) — Isolated Yahoo Finance quote/news links, SEC EDGAR links, and opt-in `yfinance` headline lookup (strictly separated from the `2026-12-04` point-in-time valuation snapshot).
  - [`core/scenario_bridge.py`](core/scenario_bridge.py) & [`core/committee_demo.py`](core/committee_demo.py) — Cross-component corporate-to-portfolio downside transmission that propagates corporate refusals as `UNAVAILABLE` instead of fabricating partial losses.
- **Load-Bearing GenAI & Guardrails (`ai/`):**
  - [`ai/client.py`](ai/client.py) — Bounded-timeout Purdue GenAI Studio client (`20 req/min` rate limiter + graceful deterministic fallback).
  - [`ai/orchestrator.py`](ai/orchestrator.py) — Unified two-state conversational orchestrator handling clarification gates, contextual follow-ups, authentic stage progress, deterministic fallbacks (`DETERMINISTIC_FALLBACK`), and session AI deduplication (`ai_call_cache`).
  - [`ai/corporate_analyst.py`](ai/corporate_analyst.py) — Extracts verbatim SEC 10-K risk citations, validates scenario proposals against DCF eligibility, and enforces explicit `human_confirmed=True` execution gating (`execute_confirmed_scenario_proposal()`).
  - [`ai/output_validator.py`](ai/output_validator.py) — Numerical allowlist grounding, filing quote verification, mandate contradiction detection, and stale-state enforcement.
  - [`ai/portfolio_analyst.py`](ai/portfolio_analyst.py), [`ai/trade_analyst.py`](ai/trade_analyst.py), [`ai/risk_analyst.py`](ai/risk_analyst.py), [`ai/report_generator.py`](ai/report_generator.py), [`ai/workflow_router.py`](ai/workflow_router.py) — Bounded corrective retry (`run_with_bounded_correction`) across all AI workflows plus follow-up intent detection.
- **Dumont AI Advisor User Journey (`app.py`, `ui/`):**
  - **Minimalist Welcome Entry ([`ui/welcome.py`](ui/welcome.py)):** Full-screen session welcome page (`DUMONT AI ADVISOR`) with centered `Next ->` transition, hidden sidebar until entering workspace, and unobtrusive `Home` return option.
  - **Two-State `AI Workspace` ([`ui/pages/ai_workspace.py`](ui/pages/ai_workspace.py)):** State A renders prompt composer and `on_click` shortcuts (`Try asking` pills & `Suggested analyses` cards that populate without auto-executing); State B transitions into a chronological `st.chat_message` thread with 8-section financial briefings, inline clarifications, follow-ups, `New Chat`, and explicit portfolio mutation confirmation gates.
  - **Point-in-Time Signature Caching ([`ui/cache.py`](ui/cache.py)):** Caches immutable `2026-12-04` portfolio analytics (`132.59 ms -> 0.496 ms`), historical series, and DCF valuations keyed strictly on portfolio SHA-256 signature and `as_of_date`.
  - **Preserved `5+2` Analytical Pages & Technical Inspector:** `AI Workspace`, `My Portfolio`, `Investment Research`, `Decision Lab`, `Reports`, `Methodology & Validation`, `Settings`, plus [`dev_dashboard.py`](dev_dashboard.py).

---

## 2. Quick Start & Clean-Clone Reproduction (Windows PowerShell)

```powershell
# 1. Clone repository & enter folder
git clone https://github.com/river313/Portfolio-Intelligence-AI.git
Set-Location Portfolio-Intelligence-AI

# 2. Install Python dependencies (verified on Python 3.13.15)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Optional: Configure local Purdue GenAI Studio key for live AI mode
# (Without .env, the app runs deterministically with Manual Protocol Mode for AI prompts.)
Copy-Item .env.example .env
# Edit .env locally to populate GENAI_API_KEY=... (never commit .env)

# 4. Run full automated test suite (52/52 tests, including AppTest welcome/shortcut/conversation/PDF checks)
.\.venv\Scripts\python.exe run_tests.py

# 5. Run deterministic engine & bridge CLI summary
.\.venv\Scripts\python.exe scripts\demo_phase2b.py

# 6. Optional: Re-fetch local Yahoo Finance raw price cache (excluded from Git for licensing)
.\.venv\Scripts\python.exe scripts\fetch_all_data.py

# 7. Launch the Portfolio Intelligence AI web application
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```

---

## 3. Verified Validation & Submission Documentation

- **Automated Test Suite:** `52/52` passing (`run_tests.py`), including regression checks for Dumont welcome gating (`Next ->` / `Home`), pre-widget `on_click` shortcuts, two-state clarification/follow-up orchestration, `$250k` withdrawal / `$100k` contribution reconciliation, UI percentage-point units, transaction-cost-adjusted issuer limits, bounded AI corrective retries, validator rejection of `$100k`/`$20k` contradictions, `pypdf` PDF reconciliation, AI dedup caching, and offline deterministic fallback.
- **Rubric Evidence Matrix:** [`docs/rubric-evidence-matrix.md`](docs/rubric-evidence-matrix.md)
- **Frozen Visible Outputs:** [`visible_output.json`](visible_output.json)
- **Committee Decision Memo:** [`docs/decision-memo.md`](docs/decision-memo.md)
- **Validation, Sensitivity & Live AI Challenge Log:** [`docs/validation-and-ai-use.md`](docs/validation-and-ai-use.md)
- **Locked Changed-Input Record (AI-Off Prediction & Reconciliation):** [`docs/locked-changed-input-record.md`](docs/locked-changed-input-record.md)
- **Data Provenance & Cutoffs:** [`docs/data-provenance.md`](docs/data-provenance.md)
- **Legacy Reuse & Repairs:** [`docs/reused-components.md`](docs/reused-components.md) & [`docs/legacy-repair-plan.md`](docs/legacy-repair-plan.md)
- **Launch Post Draft:** [`docs/launch-post.md`](docs/launch-post.md)
- **Official Submission Manifest:** [`project-submission-manifest.csv`](project-submission-manifest.csv)

---

## 4. Known Scope Boundaries & Limitations

- **ETF Look-Through (`M7_LOOKTHROUGH_ISSUER`):** Constituent weights for pooled ETFs (`SPY`, `QQQ`, `ACWI`, `LQD`, `IEF`, `BIL`) are not bundled and are flagged `UNAVAILABLE` rather than silently passed.
- **Corporate DCF Eligibility:** Commercial bank `JPM` is explicitly refused (`REFUSED (Unsupported Financial Institution)`), and `NVDA`/`MSFT`/`COST` DCFs are deferred in MVP.
- **IREN Valuation Structure:** Base FCFF DCF (`$8.26/sh` vs. `$14.48` close) carries `HIGH_TV_DEPENDENCE_GT_100PCT` (`>100%` of EV from terminal value) and triggers a hard `$500.0M` minimum-cash model refusal under severe combined revenue/margin/CapEx stress (`$282.66M < $500.00M` in FY2031E).
- **Cold-Clone Historical Drawdown:** Because raw Yahoo Finance CSV caches (`data/cache/`) are gitignored for licensing compliance, fresh clones fall back to [`data/snapshots/price_methodology_audit.json`](data/snapshots/price_methodology_audit.json) and safely report `historical_max_drawdown_pct = None` until `scripts/fetch_all_data.py` runs.
- **Rate Limiting:** Live Purdue GenAI Studio calls (`gpt-oss:120b`) are client-throttled to `20 requests/minute`.
