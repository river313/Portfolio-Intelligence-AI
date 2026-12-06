# Official Capstone Requirements & 400-Point Rubric Reconciliation

**Course:** FIN 43900 — Applied Financial Modeling & Corporate Valuation (Fall 2026, Purdue University)  
**Author / Student:** Elliot  
**Official Sources Checked (2026-12-06):**
- Course Assignment Spec: [`CinderZhang/FIN43900-Fall2026/projects/capstone-integrated-financial-analysis-system.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/capstone-integrated-financial-analysis-system.md)
- Student Checklist: [`CinderZhang/FIN43900-Fall2026/projects/major-project-student-checklist.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/major-project-student-checklist.md)
- Submission Architecture: [`CinderZhang/FIN43900-Fall2026/PROJECT-SUBMISSION-ARCHITECTURE.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/PROJECT-SUBMISSION-ARCHITECTURE.md)
- AI Boundary Card: [`CinderZhang/FIN43900-Fall2026/projects/AI-BOUNDARY-CARD.md`](https://github.com/CinderZhang/FIN43900-Fall2026/blob/main/projects/AI-BOUNDARY-CARD.md)
- Purdue GenAI Studio API Guide: [`docs.rcac.purdue.edu/services/genai/api/`](https://docs.rcac.purdue.edu/services/genai/api/)
- Official 400-Point Analytic Rubric (Brightspace PDF, Fall 2026)

---

## 1. Verified Official Rules (Resolving Differences vs. Project 1 & Project 2)

| Rule Area | Official Capstone Requirement | Impact on Our Architecture |
|---|---|---|
| **Markdown, Not PDF** | Owner ruling `2026-10-13`: `docs/decision-memo.md` and `docs/validation-and-ai-use.md` are Markdown files in `docs/` (attached as `.md` to Brightspace). No PDF compilation required. | Author `docs/decision-memo.md`, `docs/validation-and-ai-use.md`, and `docs/launch-post.md` directly in Markdown. |
| **Edition A & Edition B** | Owner rulings `2026-10-14` & `2026-11-10` (`AI-BOUNDARY-CARD.md`, `major-project-student-checklist.md`, `capstone-integrated-financial-analysis-system.md`): Project 2 and the Capstone have **no Edition A AI-off checkpoint**. *"Edition A and Edition B are yours to keep and compare; neither is submitted."* AI is open from the start. | Preserve an honest, dated personal baseline record (`docs/edition-a-baseline.md`) documenting prior Project 1/2 baselines without misrepresenting an empty scaffold as an AI-off Edition A submission. |
| **Locked Changed-Input Record** | Still **strictly required** (`PROJECT-SUBMISSION-ARCHITECTURE.md` & 400-pt rubric Category 5): Elliot must write a human-authored AI-off prediction, commit it to GitHub *before* running the locked scenario, then execute and reconcile predicted vs. actual direction and decision effect. | Enforce a strict hold on selecting/running the official locked scenario until Elliot commits his independent prediction in Phase 2E. |
| **Two-Part Committee Decision** | Must recommend **both**: (1) the investment action with explicit conditions and reversal triggers, AND (2) whether the committee should **approve, revise, defer, or reject the system for decision use**. | Both recommendations will be modeled explicitly in `Committee Decision`, `visible_output.json`, and `docs/decision-memo.md`. |
| **Cross-Component Integration** | At least one corporate component and one investment component pass at least one material input between them; plus **at least one cross-component test** (a contradiction between components or failure of a shared input). | Corporate assumptions drive 3-statement FCFF valuation scenario -> stock downside shock -> portfolio downside exposure; shared `DGS10` risk-free rate and quality/DCF refusal gates connect both halves. |
| **Load-Bearing GenAI Component** | Must use **Purdue GenAI Studio API** (`https://genai.rcac.purdue.edu/api/chat/completions`, `GENAI_API_KEY`) for work Python cannot do, with output guards and one documented challenge/correction. If API fails, the **manual fallback protocol** (exact prompt + pasted output + validation) is admissible. | Implement `ai/` module with schema, citation, enum, and anti-hallucination guards plus Manual Protocol Mode. |
| **Two Opening Disclosures** | Required at the top of `README.md`, `docs/decision-memo.md`, `docs/launch-post.md`, and all three videos: (1) which AI was used and for what; (2) analysis & decision belong to Elliot; educational demonstration, not investment advice. | Embed standardized opening disclosures across all deliverables. |
| **Launch Post & Videos** | `docs/launch-post.md` (~800 words, draft required; publishing optional/ungraded). Three YouTube links (Unlisted/Public, face on camera, corrected transcripts): Video 1 $\le$ 6:00, Video 2 $\le$ 10:00, Video 3 $\le$ 8:00 (opens with live running app). | Video and final submission rows are tracked in a **14-row** manifest (12 shared rows + `Launch-post draft` + `AI-component pointer`). |

---

## 2. 400-Point Analytic Rubric Alignment (Target: 380–400 / 400)

*Decision-ready floor: 360 pts | Strong: 340 pts | Developing: 280 pts | Minimal: 160 pts.*

| Criterion | Max Pts | Decision-Ready Anchor | How System Design Satisfies Anchor |
|---|---:|---|---|
| **1. Problem Definition & Decision Usefulness** | **60** | Intended user, action, horizon, constraints, Edition A/B boundary, and committee ask are explicit; analysis changes a real decision. | Configurable user/institutional portfolio IPS + one concrete reproducible Committee Decision case (e.g., evaluating a portfolio trade into `IREN` vs. benchmark/quality peers) with explicit two-part ask. |
| **2. Data Integrity & Traceability** | **60** | Material inputs have source, as-of date, definitions, transformations, exclusions, and reproducible lineage; revisions/licensing/privacy handled. | Common cutoff (`2026-12-04`), public-domain SEC XBRL/filing snapshots, ALFRED/FRED `DGS10` vintage audit, reproducible `yfinance` retrieval script (respecting Yahoo redistribution rules), zero silent synthetic fill. |
| **3. Financial Soundness & Judgment** | **80** | Conventions, units, bridges, benchmarks, constraints, and scenarios are correct; recommendation is a defensible range/action with risks and reversal triggers. | Legacy bugs repaired (CapEx recalculation, net vs. gross filter, active covariance propagation, `JPM` DCF block, unlevered FCFF tax); strict separation of historical, CAPM expected, DCF upside, and scenario outcomes. |
| **4. Technical Execution & Usability** | **60** | Clean user can reproduce visible result; architecture/data flow coherent; errors, credentials, dependencies, and output handled safely. | Single-command cold run (`python run_tests.py` + `streamlit run app.py`), `.env.example`, modular `core/` + `ai/` + `ui/`, fail-closed error handling, `visible_output.json`. |
| **5. Validation, Sensitivity & Reproducibility** | **100** | Known answers, complete Locked Changed-Input Record (AI-off prediction + predicted/actual decision effect), robustness/failure tests, AI-output checks, cold-run evidence targeting highest-risk claims. | Automated known-answer tests, cross-component contradiction tests, AI guard fault-injection tests, cold-run log, and Elliot's AI-off Locked Changed-Input Record (held until Phase 2E). |
| **6. Professional Communication** | **40** | Memo, README, manifest, transcripts, and three distinct videos are accurate, concise, internally consistent, accessible, and fit their audiences. | Institutional dark-navy UI, consistent numerical reconciliation across UI/JSON/memo/videos, complete 14-row manifest + `docs/launch-post.md`. |

---

## 3. Official 14-Row Capstone Submission Manifest Schema

Per `PROJECT-SUBMISSION-ARCHITECTURE.md` ("Capstone-only extensions"):
1. `Data card and provenance` (`docs/data-provenance.md` / data cards)
2. `Repository` (GitHub URL)
3. `Visible executed output` (`visible_output.json`)
4. `Decision memo or deck` (`docs/decision-memo.md`)
5. `Validation-and-AI-Use` (`docs/validation-and-ai-use.md`)
6. `Research-Evolution / Edition A-B Note` (optional personal note per owner ruling `2026-11-10`; mark `"Not required per Capstone owner ruling 2026-11-10; personal baseline kept in docs/edition-a-baseline.md"`)
7. `Video 1` ($\le$ 6:00, YouTube Unlisted/Public)
8. `Transcript Video 1` (`docs/transcript-video-1.txt`)
9. `Video 2` ($\le$ 10:00, YouTube Unlisted/Public)
10. `Transcript Video 2` (`docs/transcript-video-2.txt`)
11. `Video 3` ($\le$ 8:00, YouTube Unlisted/Public, opens with live app)
12. `Transcript Video 3` (`docs/transcript-video-3.txt`)
13. `Launch-post draft` (`docs/launch-post.md`, ~800 words; Capstone extension)
14. `AI-component pointer` (Exact file path + function name in `ai/` + validation evidence location; Capstone extension)
15. *(Optional non-required)* `Optional deployed output` (`app.py` / Streamlit URL if deployed)
