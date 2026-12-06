# Portfolio Intelligence AI — FIN 43900 Capstone

**Student / Lead Analyst:** Elliot  
**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Common Analysis Cutoff:** `2026-12-04`  
**Development Stage:** Phase 2A Foundation Complete (Engines & UI scheduled in Phase 2B–2D)

---

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** This system is developed with AI assistance: Google Gemini / Antigravity is used for repository inspection, code scaffolding, and test engineering, and Purdue GenAI Studio (`https://genai.rcac.purdue.edu/api`) will power the system's qualitative filing risk and contradiction analyst in Phase 2C. All financial architecture, parameters, verification checks, and final committee judgments belong solely to Elliot.
> 2. **Academic Disclaimer:** This system is an educational demonstration prepared for FIN 43900 at Purdue University and does not constitute investment advice, fiduciary counsel, or a solicitation to buy or sell any security.

---

## 1. Repository Purpose & Scope (Phase 2A)

Portfolio Intelligence AI integrates corporate fundamental valuation and screening (`IREN-research` heritage) with institutional portfolio risk, mandate auditing, trade simulation, and macroeconomic point-in-time analysis (`Project-2` heritage) into one unified decision platform.

**Phase 2A Deliverables Currently Implemented:**
- Isolated Git repository initialized separately from `IREN-research` and `Project-2`.
- Official capstone requirement & 400-point rubric reconciliation ([`docs/official-requirements-reconciliation.md`](docs/official-requirements-reconciliation.md)).
- Verified provenance & SHA-256 archive of all reused legacy modules ([`docs/reused-components.md`](docs/reused-components.md) & `legacy_reused/`).
- Honest Edition A/B baseline documentation ([`docs/edition-a-baseline.md`](docs/edition-a-baseline.md)).
- Canonical dataclasses & 12-security capability matrix ([`core/models.py`](core/models.py), [`core/universe.py`](core/universe.py)).
- Reproducible SEC EDGAR, FRED/ALFRED, and `yfinance` data pipeline ([`scripts/fetch_all_data.py`](scripts/fetch_all_data.py)) + audit metadata ([`docs/data-provenance.md`](docs/data-provenance.md)).
- Phase 2A data-validation test suite ([`run_tests.py`](run_tests.py), [`tests/test_phase2a_data.py`](tests/test_phase2a_data.py)).

---

## 2. Quick Start & Verification Commands (Windows PowerShell)

```powershell
# 1. Install dependencies
& "..\Python-3.13.15\python.exe" -m pip install -r requirements.txt

# 2. (Optional) Refresh local market price cache & snapshots
& "..\Python-3.13.15\python.exe" scripts\fetch_all_data.py

# 3. Run Phase 2A data & model validation suite
& "..\Python-3.13.15\python.exe" run_tests.py
```

### Environment & Credential Configuration
Copy `.env.example` to `.env` locally when configuring Purdue GenAI Studio in Phase 2C:
- `GENAI_API_KEY` (kept strictly local / never committed)
- `GENAI_BASE_URL=https://genai.rcac.purdue.edu/api`
- `GENAI_MODEL=gpt-oss:120b`
- `SEC_EDGAR_EMAIL=river313@purdue.edu`

---

## 3. Known Phase 2A Limitations
- Full 3-statement DCF, Trade Simulator, Corporate-to-Portfolio Scenario Bridge, Guarded AI Analyst, and the 9-tab Streamlit UI are **not yet built** (scheduled for Phases 2B–2D).
- `AAPL_10K_excerpts.json` currently captures Item 7 MD&A (9,000 chars) while `Item 1A` heading extraction returned 0 chars due to HTML layout formatting; parser refinement is logged for Phase 2C.
- `IREN` IPO (`2021-11-17`) limits the common 12-ticker aligned price window to `2021-11-17`–`2026-12-04` (`60` complete monthly return periods).
- Raw Yahoo Finance CSVs remain in gitignored `data/cache/prices/` to respect data-redistribution terms.
