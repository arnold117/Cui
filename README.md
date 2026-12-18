# 淬 · Cui

[![CI](https://github.com/arnold117/Cui/actions/workflows/ci.yml/badge.svg)](https://github.com/arnold117/Cui/actions/workflows/ci.yml)

**A research environment that argues with you, and never decides for you.**

Cui is built around reading a paper. You open one, in full text whenever a legal open copy exists, and write your own judgment next to the paragraph that prompted it. While you keep reading, Cui splits each sentence you write into parts and checks who has already done each part, quoting the passage it found. When you ask, it looks for evidence against you or asks you one question. Your sentences collect into a proposal outline. Every sentence in that outline is yours: Cui only puts them in order.

| Where you stopped last time | Your judgment, next to the paragraph, checked part by part | Your sentences, in a proposal outline |
|---|---|---|
| ![Home](docs/img/flow-home.png) | ![Reading](docs/img/flow-read.png) | ![Outline](docs/img/flow-board.png) |

The interface is in Chinese for now. The sentence in the screenshots was written while reading Brunyé et al. 2025 (JAMIA). The quick check found Qazi et al. 2026, a randomized trial that tested exactly this, and Zhou et al. 2026, which reports no anchoring effect but in a different setup, and it says how the setup differs.

> **Status: early, under active development.** Solo project. The reading page (`/flow`, now the home page) is the current product; the earlier question-workspace UI is still served at `/universe`. Feedback and arguments are welcome in [Issues](https://github.com/arnold117/Cui/issues).

## The one rule

> **Automate evidence-gathering. Never automate verdicts.**

The model searches, grounds, finds contradictions and attacks your claim. Only you decide whether it survives.

**Enforced in the code today:**

- **No machine-written verdicts.** No code path writes one, not even as a suggestion. A verdict is a user action and requires a written reason.
- **A verdict isn't a boolean:** survived, or one of four causes of death: refuted, not worth it, boundary, or circumstantial. Circumstantial requires a revival condition.
- **Evidence is supports / contradicts / silent / cannot assess.** "Nothing found" is a first-class result, kept apart from "couldn't tell": a failed parse is never recorded as silent.
- **Confirmed counter-evidence always gets raised.** Confirming a contradiction puts a challenge on the board from a fixed template, with no LLM call.
- ***Survived* means the claim held up this round, not that it's true**, and the UI says so.

**Design rules, not fully built yet:**

- **The attacker may read your history; the judge never does.** Only kills feed the challenger, never survivals. (Prototyped June–July 2026; archived in the redesign, not in the current code.)
- **Precedents are picked by cause of death, not topic.** A cause of death that recurs across topics is a habit of your method, and topic-overlap retrieval throws exactly those away.
- **No ghost-writing.** While an idea is still forming, the system asks and never drafts your claim. (The reading page follows this: every sentence in the outline is yours. In the earlier UI, the free-form claim path follows it and the guided literature mode doesn't.)
- **The Lens reads only gated trajectories.** (Not in the current code; parked ideas already live in a separate sealed store.)

Full write-up: [Automate the evidence, never the verdict](https://arnold117.github.io/blog/2026/automate-evidence-never-verdicts/)

## What works today

**The reading page (`/flow`)**

- **Find a paper:** name a topic in Chinese or English, paste a DOI, or drop in a PDF. Three papers come back in about ten seconds, ones with readable full text first. Full text comes from the open copies OpenAlex lists, PubMed Central / Europe PMC, and arXiv; when none can be fetched, the main button opens the publisher page so you can drop the PDF in.
- **Write next to the paragraph:** ask about a term or write what you think, in plain words. Answers are checked against the paper's text; one that can't be found there is labelled as Cui's own interpretation.
- **Quick check (who has done this?):** each sentence is split into parts, and each part is marked *someone did this*, *someone did this and found the opposite*, or *something close*, with the quoted passage and a link to the paper. Nothing found shows as "can't conclude yet", never as "nobody has done this". A failed search shows as failed, never as zero results. About 6–8 seconds and under two cents a sentence.
- **Is anyone against this? / Ask me a question:** only on request. The opposite claim is searched for and any difference in setup is spelled out.
- **Outline:** your sentences sorted into background / question / still unclear / what I'll do, one suggested link between two sentences at a time, copyable as text.
- **Things on hand and "done for today":** several threads at once, each with its own papers. The day closes with what you wrote, who has done it, and which parts the quick check did not find done (in red, worth coming back to); the home page opens on where you stopped.

**The earlier question-workspace UI (`/universe`)**

- **Question workspaces:** explore → write a claim → immutable review rounds (LLM challenges) → evidence candidates through the evidence gate → your verdict → landscape summary and gap list.
- **Literature dialogue:** a guided six-step session: (1) candidate hypotheses and search terms for your question; (2) the agent proposes papers (from your corpus, or arXiv / OpenAlex) with reasons, you pick 1–5 and get a landscape summary; (3) you write a claim; (4) a review round, including challenges from the literature; (5) a gap; (6) you decide where the conclusion goes (a research direction, or just this session), with a related-work draft as an export.

## Roadmap / Active Iterations

The next two modules build on the reading page. Each checkbox is sized to land as one PR.

1. **From a red part to the next paper.** A part of your sentence that the quick check did not find done stays red, and today that is where it stops. This module turns each red part into where you read next, so reading, writing and checking become a loop.
   - [ ] "Find a paper for this" on a red part: search with that part's own words (`find_papers` with the part as the topic), skipping papers already in the thread.
   - [ ] On the home page, each red part from last time opens straight into its suggested paper.
   - [ ] When a later sentence's check finds that part done, the red clears and shows which paper and which quoted passage cleared it; a part is never cleared without a quote.
   - [ ] Red parts can be placed in the outline's *still unclear* row. They are the user's own words, so the outline stays all yours.

   Touches: `backend/cui/research_universe/flow_board.py` (`red`, `last_red`), `backend/cui/find_papers.py`, `backend/cui/research_universe/api/flow.py`, `frontend/src/features/flow/` (`FlowPage.tsx`, `Check.tsx`, `Board.tsx`)

2. **Deep check: an auditable answer for one red part.** The quick check is one fast pass and can miss. On request, a deep check turns one red part into a bounded, auditable answer to "has anyone done this?": every search logged, coverage judged per dimension against quoted passages, and a conclusion only you sign. It runs on the agent + ledger tool in `backend/cui/proof.py`, which already records a failed search as a failure, never as zero hits. Spec: [PRD](docs/prd-gap-proof.md) (Chinese).
   - [ ] Start it from a red part as a background job, with a spending cap the user sets first (the one complete run so far took about 12 minutes and about $9).
   - [ ] Search PubMed, OpenAlex and Europe PMC, with the searches and their failures shown in the result.
   - [ ] Require full text before a paper is judged to fully cover a dimension; a paper read only in abstract can never prove absence.
   - [ ] Citation chasing: follow the references and citing papers of the closest matches (`proof.py cites`).
   - [ ] Benchmark recall against the included studies of a published systematic review (Chen 2023: 26 of 31 so far), and against a general-purpose LLM with retrieval on the same questions.

   Touches: `backend/cui/proof.py`, `backend/cui/proof_protocol.md`, `backend/cui/quick_check.py`, `backend/cui/research_universe/api/flow.py`, `frontend/src/features/flow/Check.tsx`

**Later.** Design rules from the earlier question-workspace UI. The reading page has no verdict step, so each needs rethinking before it fits:

- **The attacker reads your history; the judge never does.** Feed only your past kills to the challenge generator; the archived kill-only selection is in `backend/cui/legacy_archive/lens/precedent.py`.
- **Precedents by cause of death, not topic.** Retrieve past kills by how they died, across topics, so a flaw that recurs in your method surfaces even when the subjects share no words.
- **The Lens reads only gated trajectories.** Learn only from claims you ruled on, never from parked ideas or unfinished rounds; parked ideas already live in `backend/cui/research_universe/store/sealed_park_store.py`.

## Running locally

You need Python 3.11+, Node 22+, PostgreSQL, and an LLM key (Anthropic, or any OpenAI-compatible provider such as DeepSeek). The reading page's quick check uses DeepSeek's web search API, so it needs a DeepSeek key as `CUI_LLM_KEY` (with `CUI_LLM_BASE_URL=https://api.deepseek.com/v1`); with another provider, the check says it could not search rather than reporting nothing found.

```bash
# backend
cd backend
pip install -e ".[llm,dev]"            # in a fresh venv / conda env
cp .env.example .env                   # fill in CUI_LLM_* and CUI_DATABASE_URL
createdb cui                           # the database CUI_DATABASE_URL names
export $(grep '^CUI_DATABASE_URL=' .env) && alembic upgrade head
uvicorn "cui.api.app:create_app" --factory --port 8000

# frontend (second terminal)
cd frontend
npm install && npm run dev             # proxies /api to :8000
```

- Tests: `cd backend && pytest -m "not live"`
- PostgreSQL integration tests: set `CUI_TEST_DATABASE_URL` to a disposable database (never your app database: some tests wipe it). The tests also create and drop their own temporary databases. Unset, they are skipped.
- Layer contracts (from the repo root): `make lint-contracts`
- CI (GitHub Actions) runs the layer contracts, the non-live tests against PostgreSQL, and the frontend build and tests on every push and pull request.
- Real-LLM journey canary (makes paid API calls, not part of CI): `make canary-journey`

## Architecture

- **kernel:** events, fences, projections, gates. No LLM or HTTP imports, checked by import-linter (`make lint-contracts`).
- **SDK:** Python interfaces plus a thin REST adapter (FastAPI).
- **host and plugins:** LLM providers, literature search, and the React + TypeScript UI.

Every claim's history is an append-only event stream, and its status is computed from those events, never stored.

## Docs

The design docs are mostly in Chinese.

- [Domain glossary](CONTEXT.md): the vocabulary behind the rules above (it also covers concepts from the archived June–July prototype)
- [Reading page spec](docs/spec-flow-scenes.md) · [quick check probe](docs/quickcheck-probe-2026-12-17.md)
- [Product requirements](docs/prd-research-universe.md) · [MVP spec](docs/spec-research-universe-mvp.md) · [UX spec](docs/spec-research-universe-ux.md) · [Visual spec](docs/spec-research-universe-visual.md)
- Development notes: [v5 merge spec](docs/spec-v5-merge.md) · [handoff](docs/v5-handoff.md) · [slice0 plan](docs/plan-v5-slice0.md) · [slice1 plan](docs/plan-v5-slice1.md)
- [Historical specs](docs/archive/pre-research-universe/)

## History

Cui (formerly [LitScribe](https://github.com/arnold117/LitScribe), a literature-review engine) has been in development since January 2026. The current version is a redesign started in June 2026.

## License

MIT
