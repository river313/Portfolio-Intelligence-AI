# Phase 2B Implementation Plan (Pending Elliot Approval)

**Prerequisite:** Completion and review of Phase 2A foundation, data snapshots, and data-validation tests.  
**Constraint:** Still keep the **Locked Changed-Input Record** (`docs/validation-and-ai-use.md`) unexecuted until Elliot independently writes and commits his AI-off prediction in Phase 2E.

---

## Phase 2B Scope — Deterministic Engines & Corporate-to-Portfolio Bridge

1. **`core/corporate_dcf.py`**
   - Implement parameterized 3-statement pro-forma engine adapted from `legacy_reused/proforma_iren.py` + `run_analysis_uncommitted.py`.
   - Fix **CapEx scaling** inside the year-by-year loop so PP&E, D&A, taxes, cash, facility draws, and balance-sheet checks recalculate consistently.
   - Fix **unlevered FCFF tax calculation** (`EBIT` + unlevered NOL schedule) and document numerical reconciliation against Project 1's `$12.12/sh` baseline.
   - Support **IREN** (digital compute / deferred revenue / zero inventory) and **AAPL** (standard mature corporate working capital), while **refusing** DCF for `JPM` (financial institution) and clearly labeling `NVDA`, `MSFT`, `COST` as screening-only in MVP (expandable later).
   - Implement Bull / Base / Bear scenarios and sensitivity spans.

2. **`core/sec_fundamentals.py`**
   - Adapt `legacy_reused/legend_sec.py` to load local SEC XBRL snapshots in `data/snapshots/sec/` (offline-safe cold run) with live SEC EDGAR refresh option.
   - Compute 5-year Buffett, Graham (configurable threshold), and Burry quality checks across all 6 equities (`IREN`, `AAPL`, `NVDA`, `MSFT`, `COST`, `JPM`), honoring `"not found"` / `"NOT KNOWN"` gaps.
   - Note IFRS Form 20-F limitation for `IREN` FY2024 vs. US GAAP Form 10-K FY2025–FY2026.

3. **`core/portfolio_engine.py` & `core/mandate_engine.py`**
   - Combine `project2_portfolio.py`, `lab15_portfolio.py`, and `project2_mandate.py` to support arbitrary user portfolios (weights, quantities, prices, cash, custom benchmark, custom IPS constraints) plus a selectable **Meridian Foundation Preset**.
   - Repair gross-vs-net filtering, active covariance propagation, dynamic liquidity (`redemption_days <= window`), and single-issuer aggregation (`<= issuer_limit`).
   - Compute historical returns/volatility/Sharpe from verified price snapshots separately from forward CAPM expected returns ($R_f = \text{DGS10} + \beta \cdot \text{ERP}$).

4. **`core/trade_simulator.py`**
   - Implement before/after transaction simulation (buy, sell, increase, reduce, rebalance; funded via cash, asset sales, or new capital contribution).
   - Output pre- vs. post-trade expected return, expected dollar gain/loss, annualized volatility, Sharpe ratio, HHI / top-holding concentration, asset/sector exposure, correlation shift, parametric VaR + scenario downside impact, and mandate compliance verdict.

5. **`core/scenario_bridge.py`**
   - Implement the measurable corporate-to-portfolio bridge:
     - Corporate operating assumption change (e.g., IREN gross margin or revenue energization path, or AAPL revenue/margin shock) $\rightarrow$ 3-statement DCF scenario repricing $\rightarrow$ stock-level downside shock $\rightarrow$ portfolio-level dollar/percentage drawdown impact.
     - Shared `DGS10` interest-rate shock affecting **both** corporate DCF discount rate and bond/equity portfolio valuation (explicitly distinguishing prospective bond yield from immediate duration-approximated bond price impact).

6. **Phase 2B Automated Test Suite (`tests/test_core_engines.py`)**
   - Known-answer reconciliation tests (Project 1 & Project 2 benchmarks + documented repair deltas).
   - Cross-component shared-input and contradiction tests (e.g., `JPM` DCF refusal, non-PSD matrix refusal, `g >= WACC` refusal, corporate shock measurably shifting portfolio downside, issuer limit breach on trade simulation).

---

## Subsequent Phases (After Phase 2B)
- **Phase 2C:** Guarded Purdue GenAI Studio analyst (`ai/genai_client.py`, `ai/analyst.py`, `ai/output_guard.py`) + Manual Protocol fallback + AI guard unit tests.
- **Phase 2D:** Dark-navy 9-tab Streamlit application (`app.py` + `ui/`) + `visible_output.json` generator.
- **Phase 2E:** Cold-run testing, Elliot's AI-off prediction commit + Locked Changed-Input execution, `docs/decision-memo.md`, `docs/validation-and-ai-use.md`, `docs/launch-post.md`, 14-row manifest, and video preparation.
