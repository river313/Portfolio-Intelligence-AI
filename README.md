# Portfolio Intelligence AI — FIN 43900 Capstone

**Student / Lead Analyst:** Elliot  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Common Analysis Cutoff:** `2026-12-04`  
**Development Stage:** Phase 2B Deterministic Engines Complete (AI Analyst & 9-Tab UI scheduled in Phase 2C–2D)

---

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** This system is developed with AI assistance: Google Gemini / Antigravity is used for repository inspection, code scaffolding, and test engineering, and Purdue GenAI Studio (`https://genai.rcac.purdue.edu/api`) will power the system's qualitative filing risk and contradiction analyst in Phase 2C. All financial architecture, parameters, verification checks, and final committee judgments belong solely to Elliot.
> 2. **Academic Disclaimer:** This system is an educational demonstration prepared for FIN 43900 at Purdue University and does not constitute investment advice, fiduciary counsel, or a solicitation to buy or sell any security.

---

## 1. Repository Purpose & Scope (Phase 2B)

Portfolio Intelligence AI integrates corporate fundamental valuation and screening (`IREN-research` heritage) with institutional portfolio risk, mandate auditing, trade simulation, and macroeconomic point-in-time analysis (`Project-2` heritage) into one unified decision platform.

**Implemented Deterministic Core (`core/`):**
- [`core/models.py`](core/models.py) & [`core/universe.py`](core/universe.py) — Canonical dataclasses & 12-security capability matrix (`JPM` DCF refusal enforced).
- [`core/market_data.py`](core/market_data.py) — Strict separation of actual unadjusted closing prices vs. dividend/split-adjusted historical series + ALFRED PIT macro loader.
- [`core/sec_fundamentals.py`](core/sec_fundamentals.py) — 5-year audited SEC EDGAR XBRL screening across `IREN`, `AAPL`, `NVDA`, `MSFT`, `COST`, `JPM` with bank ratio guards.
- [`core/corporate_dcf.py`](core/corporate_dcf.py) — Repaired 3-statement pro-forma FCFF DCF (`IREN`, `AAPL`), unlevered EBIT taxes, end-to-end CapEx propagation, Bull/Base/Bear scenarios, and sensitivity spans.
- [`core/portfolio_engine.py`](core/portfolio_engine.py) & [`core/mandate_engine.py`](core/mandate_engine.py) — Flexible portfolio analytics, CAPM/yield forward return estimates (separate from trailing historical returns & DCF upside), configurable IPS rules, and honest look-through `UNAVAILABLE` labeling.
- [`core/trade_simulator.py`](core/trade_simulator.py) — Primary trade simulation engine (buy, increase, reduce, sell, sell-to-buy, rebalance) with cash/share/weight sizing and strict accounting reconciliation.
- [`core/scenario_bridge.py`](core/scenario_bridge.py) & [`core/committee_demo.py`](core/committee_demo.py) — Integrated corporate-to-portfolio downside transmission and committee demonstration harness.

---

## 2. Quick Start & Verification Commands (Windows PowerShell)

```powershell
# 1. Install dependencies
& "..\Python-3.13.15\python.exe" -m pip install -r requirements.txt

# 2. (Optional) Refresh local market price cache & snapshots
& "..\Python-3.13.15\python.exe" scripts\fetch_all_data.py

# 3. Run full Phase 2B verification suite (22 tests)
& "..\Python-3.13.15\python.exe" run_tests.py

# 4. Run Phase 2B integrated engine demonstration harness
& "..\Python-3.13.15\python.exe" scripts\demo_phase2b.py
```

### Environment & Credential Configuration
Copy `.env.example` to `.env` locally when configuring Purdue GenAI Studio in Phase 2C:
- `GENAI_API_KEY` (kept strictly local / never committed)
- `GENAI_BASE_URL=https://genai.rcac.purdue.edu/api`
- `GENAI_MODEL=gpt-oss:120b`
- `SEC_EDGAR_EMAIL=river313@purdue.edu`

---

## 3. Known Phase 2B Limitations
- Guarded Purdue GenAI Studio analyst (`ai/`) and the 9-tab Streamlit UI (`app.py` + `ui/`) are **not yet built** (scheduled for Phases 2C–2D).
- Pooled-ETF underlying constituent look-through weights (`SPY`, `QQQ`, `ACWI`, `LQD`) are not supplied and are explicitly flagged `UNAVAILABLE` by `mandate_engine.py`.
- `IREN` IPO (`2021-11-17`) limits the common 12-ticker aligned price window to `2021-11-17`–`2026-12-04` (`60` complete monthly return periods through `2026-11-30`).
- Raw Yahoo Finance CSVs remain in gitignored `data/cache/prices/` to respect data-redistribution terms; fresh clones automatically run from `data/snapshots/price_methodology_audit.json` (with historical max drawdown flagged `None` until `scripts/fetch_all_data.py` is run).
