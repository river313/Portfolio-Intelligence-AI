# Why Financial AI Needs Hard Refusals More Than Smooth Answers

**Product Identity:** **Dumont AI Advisor** (*"Intelligence behind every investment decision."*)  
**Academic Project:** **Portfolio Intelligence AI** — FIN 43900 Capstone, Purdue University  
**Author:** Elliot Rivera | **Point-in-Time Data Cutoff:** `2026-12-04`

> ### Required Opening Disclosures
> 1. **AI Use Disclosure:** Directed by Elliot Rivera with structured AI assistance: **ChatGPT** assisted with architecture planning, analytical reasoning, implementation prompts, documentation review, and quality assurance; **Google Gemini / Antigravity** assisted with repository auditing, implementation, and automated testing; and **Purdue GenAI Studio (`gpt-oss:120b`)** powers runtime qualitative 10-K risk extraction, portfolio/trade/stress commentary, critical review, Q&A, and executive reporting—constrained by deterministic Python engines (`core/`) and validators (`ai/output_validator.py`). Elliot set project direction, ran manual browser walkthroughs, verified parameters, and made all final committee decisions.
> 2. **Academic Disclaimer:** Educational capstone demonstration for FIN 43900 at Purdue University designed for finance students, analysts, and faculty reviewers; not licensed investment advice, autonomous trading software, or an offer to buy or sell securities.

---

Ask a generic chatbot to stress-test a portfolio holding a high-beta AI infrastructure stock alongside index ETFs and Treasuries, and it will almost always print confident numbers. Ask **Dumont AI Advisor** (`Portfolio Intelligence AI`) the same question under severe revenue, margin, and CapEx stress, and it may refuse to output a portfolio loss figure at all.

That refusal is the central lesson of my FIN 43900 Capstone at Purdue University.

### Connecting Corporate Valuation to Portfolio Governance

Earlier in the semester, I built two separate FIN 439 projects: Project 1 (**`IREN Limited (NASDAQ: IREN) — Corporate Finance Valuation & Decision System`**, `IREN-research`) and Project 2 (**`Meridian Foundation Reserve — Investment Management Application`**, `Project-2`). Keeping corporate valuation separate from portfolio governance hides material risks.

In our `$1,000,000` baseline portfolio (`PI-DEMO-01`: `50% SPY`, `25% IEF`, `10% AAPL`, `5% IREN`, `10% CASH`), `IREN` looks small at `$50,000`. Yet integrating covariance risk attribution with 3-statement valuation and IPS rules reveals:

- **Variance vs. Weight:** `IREN` holds **`5.00%`** of capital **but drives `32.42%` of modeled portfolio variance**, distinct from **`15.03%`** portfolio annualized volatility (`8.50%` net expected return, `0.308` Forward Sharpe).
- **Mandatory Breach:** **`AAPL` (`10.00%`) breaches the `8.00%` direct single-issuer ceiling**, making `PI-DEMO-01` `NON-COMPLIANT` before any trade.
- **Before-and-After Trade Impact:** `IREN`'s base FCFF DCF sits at **`$8.26/share`** vs. `$14.48` close (`-42.96%`), with `>100%` of EV in terminal value. Simulating a **`$50,000` `IREN` buy** lifts expected net return (`8.50%` to `9.56%`) but spikes volatility (`15.03%` to `20.22%`), drops Sharpe to `0.281`, and triggers a second issuer breach.

### Conversational Sensitivity & External Research Boundary

Dumont AI Advisor delivers before-and-after engine math inside a two-state conversational workspace supporting inline clarification and contextual follow-ups:

- **`$250,000` Withdrawal Sensitivity:** Asking *"What happens if I withdraw $250,000?"* clarifies the funding rule first. A **Proportional** withdrawal preserves allocation (`$749,774.80` post-value after `$225.20` fees, `8.50%` net return, `$63,745.23/yr` gain, `15.03%` volatility). A **Cash-First** withdrawal (`$749,849.85`, `$0` cash) exhausts cash, lifts volatility to `16.70%`, and pushes `AAPL` to `11.11%`.
- **`$100,000` Cash Contribution:** Holding `$100,000` in cash brings portfolio value to `$1,100,000.00` (`$200,000` cash, `$0` fee), shifts expected net return to `8.07%` (`$88,799.17/yr`), lowers volatility to `13.66%`, and dilutes `AAPL` to `9.09%`.
- **External Research Links:** Investment Research integrates direct **Yahoo Finance** quote/news and **SEC EDGAR** links plus opt-in `yfinance` headline lookup; when feeds are empty or offline, headlines gracefully report `UNAVAILABLE` and stay isolated from `2026-12-04` valuation models.

### When Stress Hits a Cash Floor—and Guardrails Catch AI Errors

Before running our unseen 5-driver stress test (`commit 9d5c495`), I locked human AI-off predictions expecting `IREN` below `$8.26` and portfolio loss under `10%`, while preferring to wait. Under stress (`64%` gross margin, `-8 pp` growth, `1.10x` CapEx, `+75 bps` yields, `-6%` equities), `$6,930.00M` CapEx drove FY2031E cash to **`$282.66M`**, breaching the **`$500.00M` minimum-cash modeling constraint** in `core/corporate_dcf.py`. Because the DCF refused, the predicted `IREN` price, `<10%` loss check, and individual holding losses were **`Not Evaluable`** (`UNAVAILABLE`), reinforcing our defer posture.

Live `gpt-oss:120b` testing proved why programmatic validators (`ai/output_validator.py`) are non-negotiable:

1. An Executive Report run falsely called `PI-DEMO-01` `"fully compliant"`; our validator caught the contradiction (`Attempt 1 REJECTED`) and recovered a compliant report on Attempt 2.
2. During manual browser walkthroughs, I caught AI prose claiming `AAPL` stayed at `10%` and reusing `"cash-first"` liquidity wording on the `$100,000` cash contribution, plus unsimulated `"sell $20,000"` AAPL report advice that fails after `$20` fees (`8.0002% > 8.00%`). Updated validators blocked both and verified cleanly live.
3. Under adversarial `JPM` prompting, fabricated DCF numbers were `REJECTED`, honoring `JPM`'s DCF refusal.

### Confirmed Final Committee Decisions & Limitations

My confirmed FIN 43900 decisions are: **`DEFER APPROVAL`** on `PI-DEMO-01`; **`REDUCE` `AAPL`** only via a fee-adjusted trade simulation satisfying `<= 8.00%`; **`HOLD` existing `IREN`** without adding capital; and **`CONDITIONAL APPROVAL`** of **Dumont AI Advisor** strictly for **human-supervised decision support—not autonomous portfolio management or trading**. Key limitations remain: pooled ETF look-through (`M7_LOOKTHROUGH_ISSUER`) is `UNAVAILABLE`, bank/deferred DCFs remain unsupported, `$500.0M` is a modeling floor rather than a verified contractual covenant, raw Yahoo price CSVs require running `scripts/fetch_all_data.py` on clean clones, and live Purdue API calls are capped at `20 requests/minute`.
