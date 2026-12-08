# Why Financial AI Needs Hard Refusals More Than Smooth Answers

**Author:** Elliot Rivera | **Course:** FIN 43900 Capstone — Purdue University | **As-Of Date:** `2026-12-04`

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** Built with AI engineering assistance (Google Gemini / Antigravity) and powered at runtime by **Purdue GenAI Studio (`gpt-oss:120b`)** for qualitative 10-K filing analysis, portfolio synthesis, trade review, stress interpretation, critical review, natural-language Q&A, and executive reporting—constrained by deterministic Python models and output validators. All modeling rules, locked AI-off predictions, validation checks, and final committee judgments belong solely to Elliot Rivera.
> 2. **Academic Disclaimer:** Educational capstone demonstration for FIN 43900 at Purdue University; not investment advice or a solicitation to buy or sell any security.

---

Ask a generic chatbot to stress-test a portfolio containing a high-growth AI infrastructure company alongside broad equity ETFs and Treasury bonds, and it will almost always oblige with confident numbers. Ask **Portfolio Intelligence AI** the exact same question under severe operating and capital-expenditure stress, and it may look you in the eye and refuse to give you a portfolio loss number at all.

That refusal is not a software bug. It is the central engineering lesson of my FIN 43900 Capstone at Purdue University.

### Uniting Two Halves of Finance That Usually Stay Apart

Earlier in the semester, I built two separate systems: an SEC-grounded 3-statement Discounted Cash Flow model for **IREN Limited (`IREN`)**, and an institutional portfolio governance and mandate engine (**Meridian Reserve / Balanced Portfolio**). Each worked on its own, yet keeping corporate valuation and portfolio construction disconnected creates real decision blind spots.

In our baseline `$1,000,000` Balanced Institutional Portfolio (`PI-DEMO-01`: `50% SPY`, `25% IEF`, `10% AAPL`, `5% IREN`, `10% CASH`), `IREN` looks deceptively small on paper. At `5.0%` of capital (`$50,000`), a portfolio manager might treat it as a harmless satellite position. Yet when Portfolio Intelligence AI couples covariance-driven risk attribution with 3-statement corporate valuation and institutional IPS rules:

- `IREN` represents **`5.00%`** of dollars, **but drives `32.42%` of total portfolio volatility** (`15.03%` annualized volatility overall, `8.50%` modeled net expected return, `0.308` Forward Sharpe).
- Meanwhile, **`AAPL` at `10.00%` already violates the portfolio's `8.00%` single-issuer ceiling**, making the baseline portfolio `NON-COMPLIANT` even before considering any new trade.
- Simulating a hypothetical **`$50,000` (`5%`) buy of `IREN`** pushes expected net return up to `9.56%`, **yet** spikes volatility to `20.22%`, lowers Forward Sharpe (`0.308` $\rightarrow$ `0.281`), and triggers a second single-issuer violation.
- `IREN`'s base FCFF DCF value stands at **`$8.26/share`** versus a `$14.48` market close (`-42.96%` gap), with over `100%` of enterprise value resting on terminal value beyond FY2031E.

### The Locked Changed-Input Test: Expecting Lower Value, Discovering a Liquidity Floor

To validate whether the integrated system honestly challenges human intuition, I locked a human **AI-off prediction** on GitHub (`commit 9d5c495`) *before* executing an unseen 5-driver stress test on `PI-DEMO-01`: cutting `IREN` gross margin from `70%` to `64%`, shifting annual revenue growth `-8 percentage points`, raising CapEx `+10%`, pushing 10-year Treasury yields up `+75 bps` (from `5.08%`), and shocking broad equities `-6%`.

Before running the code, I predicted `IREN` would simply drop below `$8.26/share` and that diversification into bonds (`IEF`) and cash would keep total portfolio drawdown under `10%`—while still preferring to wait before approving the portfolio.

When the deterministic engines ran, the 3-statement model balanced to zero gap across all five forecast years—but `$6,930M` of cumulative CapEx combined with early EBIT losses burned ending cash down to **`$282.66M` in FY2031E**, breaching `IREN`'s **`$500.00M` minimum cash floor**. Instead of outputting a comforting single-stock or partial portfolio number, `corporate_dcf.py` issued a hard **`MODEL REFUSAL`**, and `scenario_bridge.py` propagated **`UNAVAILABLE`** across the portfolio stress loss and `10%` downside alert check.

That outcome proved far more decision-useful than an unconstrained approximation: under simultaneous growth slowdown and CapEx overrun, `IREN` hits a corporate liquidity covenant before smooth valuation compression even finishes—reinforcing my wait/defer committee decision while adding concrete quantitative reversal triggers.

### Guarding Generative AI With Finance Rules, Not Prompt Hope

In Portfolio Intelligence AI, Purdue GenAI Studio's `gpt-oss:120b` model handles what Python cannot do cleanly: parsing SEC Form 10-K Item 1A/Item 7 text with verbatim quote citations, proposing structured stress scenarios gated behind explicit human confirmation, surfacing cross-component contradictions, and drafting committee briefings.

Testing the live API proved why deterministic validators are mandatory. When prompted to generate a 12-section Executive Portfolio Report on `PI-DEMO-01`, `gpt-oss:120b`'s first live pass hallucinated that the portfolio was **"fully compliant"**—directly contradicting the engine's `NON-COMPLIANT` ruling on `AAPL` (`10% > 8%`). Our programmatic validator (`ai/output_validator.py`) rejected Attempt 1 automatically, sent back the exact rule contradiction, and recovered a clean, accurate `VALID` report on Attempt 2. Likewise, when tested adversarially on commercial bank `JPMorgan Chase (JPM)`—where industrial FCFF DCF is methodologically invalid—an unguarded prompt fabricated `$200–$500` figures and was blocked `REJECTED`, while the guarded pipeline cleanly honored `JPM`'s DCF refusal.

True financial AI isn't about making every button print a persuasive paragraph. It is about knowing when to show `UNAVAILABLE`, when to trigger a model refusal, and when to require a human committee decision before anything executes.
