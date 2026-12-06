# Capstone Edition A / Edition B Baseline & Evidence Boundary

**Student:** Elliot  
**Course:** FIN 43900 — Fall 2026 (Purdue University)  
**Date Recorded:** 2026-12-06  

---

## 1. Verified Course Rule (Owner Rulings 2026-10-14 & 2026-11-10)

Per the official course documents verified directly from `CinderZhang/FIN43900-Fall2026`:
- [`projects/AI-BOUNDARY-CARD.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/AI-BOUNDARY-CARD.md): *"This card controls the Edition A checkpoint of Project 1; **Project 2 and the capstone have none (changed 2026-10-14), so AI is open for it from the start.**"*
- [`projects/major-project-student-checklist.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/major-project-student-checklist.md) & [`projects/capstone-integrated-financial-analysis-system.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/capstone-integrated-financial-analysis-system.md): *"**Edition A and Edition B are yours to keep and compare; neither is submitted.**"*
- [`PROJECT-SUBMISSION-ARCHITECTURE.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/PROJECT-SUBMISSION-ARCHITECTURE.md): *"For the capstone too, parts 1 and 2 above, its Edition A checkpoint and the manifest's research-evolution row do not apply; the **Locked Changed-Input Record and its AI-off prediction remain required**."*

Accordingly, this document is **not** fabricated as an AI-off Edition A submission, and an empty repository scaffold is **not** misrepresented as substantive Edition A evidence.

---

## 2. Substantive Pre-Capstone Baseline State (Personal Edition A Anchor)

The substantive starting state inherited into the Capstone comes from Elliot's two completed, verified prior systems:

1. **Project 1 Baseline (`IREN-research`, Edition A commit `2710819` on `2026-09-03` -> Edition B commit `069b01b` on `2026-11-18`):**
   - Target: IREN Limited (`NASDAQ: IREN`) from FY2026 Form 10-K (`2026-06-30`).
   - Prior Baseline Valuation: FCFF Enterprise DCF **$12.12/share** (range `$4.06`–`$19.25`), FCFE DCF `-$5.31/share`, vs. Sept 24, 2026 price `$45.73` (`WATCH / DEFER`).
   - Prior Corporate Limitation: Disconnected from portfolio allocation; hardcoded to IREN; CapEx slider in `IREN-research/app.py` did not recompute full 3-statement articulation; FCFF tax used levered EBT rather than unlevered EBIT.

2. **Project 2 Baseline (`Project-2`, latest commit `6d7c931` on `2026-11-24`):**
   - Mandate Case: Meridian Foundation Reserve (`$100.0M`, `3.0%` reserve floor, `90.0%` 5-day liquidity, `8.0%` single-issuer cap, `6.50%` net return objective).
   - Prior Candidate: Portfolio D `[0% Bills, 20% 10-Yr, 20% IG, 60% Eq]` (`6.66%` gross / `6.51%` net, `10.07%` volatility, `5.05%` probability of $>10\%$ annual loss).
   - Prior Portfolio Limitation: Disconnected from individual equity valuation/SEC filings; missing historical price series; `portfolio.py` hardcoded `liquid_pass=True` and `issuer_pass=True`; `optimize_portfolio` filtered on gross return rather than net return; `app.py` omitted active correlation matrix in Portfolio D evaluation.

3. **Capstone Edition B Target (To Be Evaluated After Phase 2B–2E):**
   - Unified multi-asset & equity decision platform integrating verified SEC fundamentals, repaired 3-statement DCF (with industry suitability gates blocking `JPM`), flexible user/institutional portfolio construction, Trade Simulator, shared `DGS10` & corporate-to-portfolio downside transmission, guarded Purdue GenAI Studio disclosure analyst, and Elliot's AI-off Locked Changed-Input Record.
