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
- **No ghost-writing.** While an idea is still forming, the system asks and never drafts your claim. (The free-form claim path follows this; the guided literature mode doesn't yet.)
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

Item 1 is the current focus; items 2–5 turn the unbuilt design rules above into code. Each checkbox is sized to land as one PR.

1. **Auditable absence proof (phase 1 direction).** Turn "has anyone done X?" into a self-serve novelty check that ends in a bounded, auditable proof: coverage judged per dimension of X against quoted passages, every search logged, and a conclusion only a human signs. Spec: [PRD](docs/prd-gap-proof.md) (Chinese). An agent + ledger CLI is being prototyped.
   - [ ] Record a failed search as a failure, never as zero hits (today the arXiv, OpenAlex and PubMed fetchers return an empty list on any error).
   - [ ] Require full text before any paper is judged fully covered; a paper read only in abstract stays marked abstract-level and can never prove absence.
   - [ ] Citation chasing: search the references and citing papers of the closest matches.
   - [ ] Benchmark recall against the included studies of a published systematic review, and against a general-purpose LLM with retrieval on the same questions.

   Touches: `backend/cui/research_universe/dialogue_sources.py`, `backend/cui/legacy_archive/search/`, `backend/cui/research_universe/domain/events.py`

2. **The attacker reads your history; the judge never does.** Feed your past kills, and only kills, to the challenge generator, while the verdict path stays blind to history.
   - [ ] A projection of your kills across workspaces (claim, cause of death, your written reason), built from `verdict_confirmed` events, with survivals excluded by construction.
   - [ ] Pass it to the three challenge prompts (first, additional, literature) and record the kills used in each challenge's `basis_refs`. Today they see only the current round: question, claim, that round's earlier attack surfaces, and any selected literature.
   - [ ] A test that `confirm_verdict` stays a user command with no LLM call and no history input, and that no survival ever reaches a prompt.

   Touches: `backend/cui/research_universe/challenge_generator.py`, `backend/cui/research_universe/application.py` (`start_review_round`, `generate_additional_challenge`, `generate_literature_challenge`, `confirm_verdict`). The June–July prototype's kill-only selection is archived in `backend/cui/legacy_archive/lens/precedent.py`.

3. **Precedents by cause of death, not topic.** Retrieve past kills by how they died (refuted / not worth it / boundary / circumstantial), across topics, so a flaw that recurs in your method surfaces even when the subjects share no words.
   - [ ] Index kills by cause of death across all workspaces in a library. Every verdict already carries its cause (`VerdictConfirmedPayload.verdict_type`); nothing in `research_universe` retrieves precedents by it yet.
   - [ ] Pick precedents for a new challenge from your most frequent causes of death, not by topic overlap. (The archived prototype took the most recent kills, and its contradiction detector ranked by shared topic words: `backend/cui/legacy_archive/lens/prefilter.py`.)
   - [ ] A test where a kill with no word overlap but the same cause is retrieved, and a same-topic survival is not.

   Touches: `backend/cui/research_universe/domain/events.py`, `backend/cui/research_universe/application.py`, `backend/cui/legacy_archive/lens/`

4. **No ghost-writing in the guided literature mode.** While the idea is still forming, the six-step dialogue asks; it never drafts your hypothesis or your gap.
   - [ ] Step 1: replace the drafted candidate hypotheses (`SYSTEM_ORIENTATION`, `POST /api/v2/workspaces/{id}/dialogue/orientation`) with questions for you to answer; keep the suggested search terms. Test that the endpoint returns no hypotheses.
   - [ ] Step 5: you write the gap's coverage statement and the model only checks it against the selected papers (the existing citation checker), instead of drafting it (`POST /api/v2/workspaces/{id}/dialogue/gap-draft`). Test that no drafted statement comes back.

   Touches: `backend/cui/research_universe/api/slice9.py`, `backend/tests/test_slice9_dialogue.py`, `frontend/src/features/research-universe/screens/WorkspaceJourney.tsx`, `frontend/src/features/research-universe/dialogueDraft.ts` (then `make contract` to regenerate the API types)

5. **The Lens reads only gated trajectories.** When the Lens comes back, it learns only from claims you put through review and ruled on, never from parked ideas or unfinished rounds.
   - [ ] A read-only projection of gated trajectories: claims with a review round and your verdict, with their challenges, answers, evidence and reasons.
   - [ ] An import-linter contract that the Lens package cannot import the sealed PARK store.
   - [ ] Port the archived cross-idea contradiction check (`backend/cui/legacy_archive/lens/`, `backend/cui/legacy_archive/services/lens_service.py`) to read only from that projection.
   - [ ] A test that a parked capture never turned into a reviewed claim, and a round without a verdict, never appear in the projection.

   Touches: `backend/cui/research_universe/store/sealed_park_store.py` (parked ideas already live here; raw captures never enter the event stream), `backend/cui/research_universe/application.py`, `backend/linter/contracts.py`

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
