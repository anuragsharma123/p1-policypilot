# PolicyPilot plan and status

Due **Sun 2026-12-13 23:59 IST = Sun 10:29 PST** (portal deadline; aim to submit by 10:00 PST). Status as of Friday 2026-12-11, 18:00.

## Milestones

| # | Milestone | What | Status | Commits |
|---|---|---|---|---|
| M0 | Setup | uv project, pytest, ruff | ✅ done | `4c0e539` |
| M1 | Ingestion | walk + classify → header readers (docx, pdf, md, html, eml) → normalise → reconcile with registry → link versions (`valid_to`, supersedes) → SQLite (311 documents, 486 versions, 496 files, 53 reconciliation entries) | ✅ done | `c7751ad` … `6f85a21` |
| M2a | Body text | `read_body` per format → heading / para / list / table blocks | ✅ done | `bf0f013` … `8285ae5` |
| M2b | Chunks | close at a heading or ≥300 words; full heading path; 8,019 chunks | ✅ done | `1ee2a40`, `2be968f`, `1865af8` |
| M2c | Embeddings | fastembed `snowflake-arctic-embed-s`, 384-dim BLOB per chunk | ✅ done | `bcc78ee` |
| M2d | As-of search | in-force filter first, then vector search; recall@5 = 59/110 questions | ✅ done | `5d13d5d` |
| M2d-2/3 | Keyword search + RRF | FTS5 + rank fusion | ✂️ cut (time) | — |
| M3a | Agent | LangChain `create_agent`, `search_policies` tool, `Prediction` schema, as-of in context | ✅ done | `7cad7e4`, `7187e91` |
| M3b | More tools | `get_case` (case DB), `count_days` / `add_days` | ✅ done; `query_cases` deferred | `bbb9e55`, `6212b05` |
| M4 | Eval runner | `check_quotes` → `to_line` → `run_batch` (batches of 20, resumable, loop-safe) | ✅ done | `4207565`, `8a3305a` |
| M4 | Baseline eval | 117 questions on Haiku: **75/117 (64%)** | ✅ done | not committed yet |
| M5 | Change feed | apply release-01/02/03 (UPSERT / RETIRE / DELETE), `changes_applied.md`, re-run eval per release | ✅ done | — |
| M6 | Knowledge graph | edges between documents | ✂️ cut | — |
| M7 | Submission | `ARCHITECTURE.md`, `EVAL_REPORT.md`, README, demo video, final Sonnet run | ⏳ Sat–Sun | — |

Tests: 257 free tests pass; 4 `llm` tests (Claude API) pass when run.

## Portal stories (AS-n)

The Launchpad board (Sprint 1) tracks the work as stories `AS-1` … `AS-14`. Commit messages that start with the story id (e.g. `AS-12: …`) are linked to the story on the portal.

| Story | Epic | Milestone | Status (2026-12-13) |
|---|---|---|---|
| AS-1 M0 setup + Design_Notes and architecture draft | Plan and architecture | M0 | done |
| AS-2 M1 ingestion | Ingestion and document registry | M1 | done |
| AS-3 M2a-c body text, chunks, embeddings | Ingestion and document registry | M2a–c | done |
| AS-4 M2d as-of vector search | Retrieval with exact citations | M2d | done |
| AS-5 M3a agent + word-for-word quote check | Retrieval with exact citations | M3a | done |
| AS-6 M5 change feed: apply releases 01-03 | Dates, versions and change releases | M5 | done |
| AS-7 business_days tool | Tools for deadlines and data | M3b | done (`count_days` / `add_days`, holidays from the case DB) |
| AS-8 M4 eval runner + baseline 75/117 | Evaluation and report | M4 | done |
| AS-9 EVAL_REPORT.md | Evaluation and report | M7 | in progress |
| AS-10 Refusal and authority prompt fixes | Conflicts and refusals | — | done (Design_Notes rule 18; EVAL_REPORT §4) |
| AS-11 ARCHITECTURE.md, README, demo video, submit | Plan and architecture | M7 | in progress |
| AS-12 Fix version lineage + cap chunks per document | Dates, versions and change releases | — | done (DB rebuilt 2026-12-13: 213 links) |
| AS-13 query_cases tool | Tools for deadlines and data | M3b | `get_case` done; `query_cases` deferred (no public question needs it) |
| AS-14 Document graph: overrides / retires / references links | Conflicts and refusals | M6 | to do |

## Baseline eval (Haiku, no tuning)

Correct = cites at least one version from the answer key, or refuses when the key has no citations. This is a proxy for the real grading.

| Question type | Score | Loops | Main cause |
|---|---|---|---|
| database | 0/7 | 2 | no case data (`query_cases` cut) |
| report_detail | 2/10 | 4 | retrieval misses the exact audit report; IA-2025-02 is scanned |
| conflict | 4/7 | 1 | older or named document beats the one that overrides it |
| multi_hop | 5/8 | 1 | two linked facts |
| deadline_calc | 5/8 | 3 | no `business_days` tool |
| document_detail | 19/30 | 0 | a similar document is cited |
| decision_detail | 4/6 | 1 | 2025 minutes instead of 2026 |
| fact | 17/20 | 0 | |
| as_of | 12/14 | 1 | Q049 needs the change feed (M5) |
| unanswerable | 7/7 | 5 | correct, but by looping |
| **Total** | **75/117 (64%)** | **18** | |

## Fixes to test after M5 (need agreement in Design_Notes first)

| Fix | Targets |
|---|---|
| refuse after 2–3 searches that find nothing | 18 loops, refusal text |
| prefer the overriding or newer document | conflict |
| k = 5 → 10 | report_detail, document_detail |
| copy exactly one sentence as the quote | failed quotes |

## To do before the final run

| Item | Why |
|---|---|
| ~~Link same-doc versions, rebuild, re-apply M5~~ | done 2026-12-13 (AS-12): 213 links; only XLS-APPROVAL v2 and XLS-ESC-v4 v4 have no previous version |
| ~~Final run on Haiku (117 questions)~~ | done 2026-12-13: 81 / 117, 0 loops (`runs/08_search_cap.jsonl` = `predictions.jsonl`) |

## To do next (after submission)

| Item | Expected gain | Effort |
|---|---|---|
| Keyword search (SQLite FTS5) merged with vector search by rank fusion | report_detail (1 / 10), document_detail, and the database citations: POL-001 v2 is ranked below the procedure DOP-211 that repeats it | 2–3 h |
| Run on Sonnet 5.5 with native structured output (`ProviderStrategy` instead of `ToolStrategy`, which Sonnet rejects) | likely the largest overall gain; unmeasured | ~30 min + a full run (~$2–3) |
| "Announced change" rule in code: a document dated before a change it announces does not override the rule in force | as_of (Q048 type) | 1–2 h |
| Full run with the document graph (`related_documents`, capped at 2 calls) | conflict, multi_hop | a full run |
| `query_cases` (read-only SQL across cases), live regulation APIs, text from xlsx / pptx | hidden questions | 1 h+ each |

## Remaining schedule

| When | Work |
|---|---|
| Fri evening | checkpoint 1: fix the Architecture check, Request review; commit baseline results; M5 change feed |
| Sat (2 h) | approve eval batches after M5 and fixes; `business_days` if time; final Sonnet run |
| Sun 06:00–10:00 PST | `ARCHITECTURE.md`, finish `EVAL_REPORT.md`, README, demo video, submit by 10:00 PST |
