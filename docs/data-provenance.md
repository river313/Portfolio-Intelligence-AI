# Data Provenance, Cutoff Policy & Source Inventory

**Common Analysis Cutoff Date:** `2026-12-04` (Friday U.S. market close)  
**Repository:** `Portfolio-Intelligence-AI`  
**Audit Date:** `2026-12-06`  

---

## 1. Common Temporal Cutoff & Anti-Lookahead Rules

All corporate filings, macroeconomic series, and market prices ingested into the system are strictly bounded by **`as_of <= 2026-12-04`**:
- **Market Prices:** Daily adjusted closing prices end at `2026-12-04` (1,267 aligned trading days from IREN's IPO on `2021-11-17`). Monthly return/covariance analytics strictly use **complete calendar months** (`2021-11-30` to `2026-11-30`, 61 month-ends / 60 monthly returns), explicitly excluding the partial 4-day December 2026 period (`2026-12-01`–`2026-12-04`) so partial-month variance never distorts annualized volatility or correlations.
- **SEC Filings:** Only annual filings with `filing_date <= 2026-12-04` are admitted.
- **Macroeconomic Data:** Historical vintages are retrieved via St. Louis Fed **ALFRED** using `vintage_date=2026-12-04` (plus `vintage_date=2026-10-05` preserved for Project 2 known-answer verification).

---

## 2. Corporate SEC EDGAR Inventory (Public Domain — 17 U.S.C. § 105)

Snapshots stored locally in `data/snapshots/sec/` and `data/snapshots/disclosures/`.

| Ticker | CIK | Entity Name | Latest Filing | Filing Date | Period End | US-GAAP Tags | IFRS Tags | Filing Limitations / Notes |
|---|---|---|---|---|---|---:|---:|---|
| **IREN** | `0001878848` | IREN Limited | `10-K` | `2026-08-27` | `2026-06-30` | 368 | 202 | Transitioned from Form 20-F (IFRS) in FY24 to Form 10-K (US GAAP) in FY25–26; Item 1A (9,000 chars) & Item 7 (9,000 chars) archived. |
| **AAPL** | `0000320193` | Apple Inc. | `10-K` | `2026-11-03` | `2026-09-26` | 512 | 0 | Item 7 MD&A (9,000 chars) archived; `Item 1A` inline heading regex returned `0` chars in HTML parser (recorded honestly; parser refinement scheduled in Phase 2C if full Item 1A text is needed). |
| **NVDA** | `0001045810` | NVIDIA CORP | `10-K` | `2026-02-25` | `2026-01-25` | 627 | 0 | Supports 5-year XBRL screening; FY2027 Q1–Q3 10-Q updates occur intra-year; DCF deferred in MVP. |
| **MSFT** | `0000789019` | MICROSOFT CORP | `10-K` | `2026-07-29` | `2026-06-30` | 562 | 0 | Supports 5-year XBRL screening; DCF deferred in MVP. |
| **COST** | `0000909832` | COSTCO WHOLESALE CORP /NEW | `10-K` | `2026-10-07` | `2026-08-30` | 476 | 0 | Item 1A (9,000 chars) & Item 7 (9,000 chars) archived; `CR = 1.06` fails strict Graham `2.0x` rule. |
| **JPM** | `0000019617` | JPMORGAN CHASE & CO | `10-K` | `2026-02-13` | `2025-12-31` | 918 | 0 | **Missing industrial CapEx & current ratio tags** (`"not found"`); Item 1A & Item 7 (9,000 chars each) archived; **FCFF DCF explicitly refused**. |

---

## 3. Macroeconomic Point-in-Time Inventory (FRED / ALFRED)

Snapshots stored locally in `data/snapshots/macro/`:

| Series ID | Description | Source / Provider | Cutoff Vintage | Last Known Obs Date | Value | Units / Frequency | Revision & Licensing Note |
|---|---|---|---|---|---:|---|---|
| **DGS10** | 10-Year Treasury Constant Maturity Yield | Federal Reserve Board (H.15) via ALFRED | `2026-12-04` | `2026-12-03` | `5.08%` | Percent, Daily (1-bd lag) | Public U.S. government release; 0 historical revisions. Project 2 cutoff (`2026-10-05` -> `2026-10-02` = `5.28%`) also archived. |
| **FEDFUNDS** | Effective Federal Funds Rate | Federal Reserve Board via ALFRED | `2026-12-04` | `2026-11-01` | `3.88%` | Percent, Monthly | Public U.S. government release. |
| **CPIAUCSL** | CPI for All Urban Consumers (SA) | U.S. BLS via ALFRED | `2026-12-04` | `2026-10-01` | `337.476` | Index (`1982-84=100`), Monthly | Public U.S. government release; subject to seasonal factor revisions. |

*(Note: Moody's `BAA` corporate yield is excluded from committed CSV redistribution due to third-party Moody's copyright notice on FRED and can be queried live on demand via `point_in_time.py` with attribution.)*

---

## 4. Market Price Series Methodology & Licensing Audit

Summary stored in `data/snapshots/price_methodology_audit.json`; raw CSV caches kept locally in gitignored `data/cache/prices/`:

- **Source & Retrieval:** Yahoo Finance via `yfinance` (`auto_adjust=True`, `actions=True`, `threads=False`), reproducible via `python scripts/fetch_all_data.py`.
- **Licensing / Redistribution Handling:** Because Yahoo Finance terms restrict public redistribution of raw price CSVs, raw daily/aligned price CSVs are **excluded via `.gitignore` (`data/cache/`)**, while verifiable audit metrics, SHA-256 checks, and exact retrieval parameters are committed.
- **Dividends & Splits Verification:**
  - `auto_adjust=True` reflects total return (dividends reinvested + stock split adjustments).
  - `NVDA` captures `2` stock-split events in `2021-01-04`–`2026-12-04` without price discontinuity.
  - All `6` ETFs (`SPY`, `QQQ`, `ACWI`, `BIL`, `IEF`, `LQD`) and dividend-paying equities (`AAPL`, `MSFT`, `COST`, `JPM`) reflect total-return dividend adjustments (`12` to `70` dividend events per ticker; `IREN` has `0` dividends/`0` splits).
- **Missing Observations:** `0` missing (`NaN`) closing prices across all 12 tickers after aligning to the common window (`2021-11-17` to `2026-12-04`, `1,267` trading days, limited by `IREN` IPO date `2021-11-17`).
- **Covariance / Correlation Hygiene:** The `12 x 12` monthly return correlation matrix over `2021-11-30`–`2026-11-30` (`60` monthly returns) passes symmetry, unit diagonal, `[-1, 1]` bounds, and positive semi-definiteness (`min_eig >= 0`).

### Snapshot Last Adjusted Close (`2026-12-04`) & Common-Window Historical Stats (`2021-11-30`–`2026-11-30`)

*Backward-looking historical figures only; NOT expected forward returns.*

| Ticker | Last Adj. Close (`2026-12-04`) | Monthly CAGR (`%`) | Monthly Ann. Vol (`%`) | Daily Ann. Vol (`%`) |
|---|---:|---:|---:|---:|
| `IREN` | `$14.48` | `-4.35%` | `119.84%` | `118.64%` |
| `AAPL` | `$345.87` | `+16.18%` | `24.19%` | `28.07%` |
| `NVDA` | `$138.81` | `+33.07%` | `50.37%` | `54.23%` |
| `MSFT` | `$450.00` | `+7.12%` | `26.56%` | `28.48%` |
| `COST` | `$1,105.04` | `+17.01%` | `23.26%` | `22.98%` |
| `JPM` | `$317.85` | `+17.45%` | `23.83%` | `24.48%` |
| `SPY` | `$728.08` | `+11.12%` | `15.44%` | `17.54%` |
| `QQQ` | `$654.41` | `+11.16%` | `20.97%` | `23.75%` |
| `ACWI` | `$151.38` | `+9.76%` | `14.71%` | `16.61%` |
| `BIL` | `$91.44` | `+3.68%` | `0.52%` | `0.29%` |
| `IEF` | `$90.88` | `-1.68%` | `7.71%` | `7.74%` |
| `LQD` | `$103.24` | `-0.97%` | `9.77%` | `8.63%` |
