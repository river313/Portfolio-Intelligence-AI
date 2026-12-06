# Phase 2C Implementation Plan — Guarded AI Financial Analyst (Pending Elliot Approval)

**Prerequisite:** Approval of Phase 2B deterministic engines.  
**Official API Target:** Purdue RCAC GenAI Studio (`https://genai.rcac.purdue.edu/api/chat/completions`, `GENAI_API_KEY` from local `.env`, never hardcoded or committed).

---

## 1. Planned `ai/` Modules

1. **`ai/genai_client.py`**
   - OpenAI-compatible client targeting `POST https://genai.rcac.purdue.edu/api/chat/completions` and `GET /api/models` with explicit timeout (`120s`), clean error handling, and **Manual Protocol Fallback** (`export_prompt_packet()` + `load_manual_response()`).
2. **`ai/analyst.py`**
   - **Primary Load-Bearing Qualitative Analyst:** Sends structured Python-verified metrics + curated 10-K Item 1A/Item 7 disclosure excerpts (`data/snapshots/disclosures/*_10K_excerpts.json`) + optional `TradeImpact` / `ScenarioBridgeResult` context to extract:
     - Material operational/financing risks
     - Thesis-vs-disclosure contradictions (e.g., contracted ARR vs. recognized GAAP revenue; buy-side upside vs. debt/capex burn)
     - Mandatory human-review flags before committee sign-off
   - **Secondary Optional Parser:** Converts natural-language trade requests (e.g., *"Buy $60,000 of IREN funded by selling SPY"*) into a structured `TransactionRequest`, which is then strictly validated and executed deterministically by `core/trade_simulator.py`.
3. **`ai/output_guard.py`**
   - Validates strict JSON schema via `jsonschema`, permitted enum classifications (`ALIGNED | CAUTION | CONTRADICTION`, severity `LOW | MEDIUM | HIGH | CRITICAL`), verbatim citation verification against the source disclosure excerpt, and anti-hallucination number verification extending `core/sec_fundamentals.py:detect_unsupported_numbers()`.
   - Fail-closed guarantee: invalid, ungrounded, or unavailable AI output sets `guard_passed=False` and `overall_stance="UNAVAILABLE"`, never entering quantitative calculations or overriding mandate checks.

## 2. Phase 2C Validation & Challenge Evidence
- Automated unit tests (`tests/test_ai_guards.py`) injecting malformed JSON, invalid enums, fake citations, and hallucinated financial numbers to prove fail-closed rejection.
- Live Purdue GenAI Studio run (or documented Manual Protocol run if no key is active) plus at least one documented student challenge/correction of an AI claim for the Validation Register.
