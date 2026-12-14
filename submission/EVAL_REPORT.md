# Evaluation report

All numbers are from our own runs on the 117 public questions in `eval/questions_public.jsonl`. Raw outputs are in `submission/runs/`.

## How we measured

| Item | Choice |
|---|---|
| Model | Claude Haiku 4.5 (`claude-haiku-4-5-20251001`) for every run below, to keep cost low |
| Score | **Proxy for the official grading:** a question is correct when the prediction cites at least one `(doc_id, version)` from the answer key, or refuses when the key has no citations. It does not judge the wording of the answer. |
| Quote check | Every citation's quote must appear word for word (after collapsing spaces and removing markdown bold) in the cited version's chunks. Failed quotes are dropped; when none are left the answer becomes a refusal. |
| Loops | The agent gets 20 steps. A question that hits the limit is written as a refusal ("Agent ran out of steps"). |
| Runs | One run per configuration. Re-running the same question can change the result (see failure 5), so differences of 1 to 2 questions are within noise. |

## 1. Baseline: scores per question type

Search: as-of filter plus vector search (top 5). Agent: one tool, `search_policies`. Change feed not applied yet.

| Question type | Correct | Loops | Refused | Main cause of misses |
|---|---|---|---|---|
| database | 0 / 7 | 2 | 6 | no tool for the case database (`query_cases` was cut for time) |
| report_detail | 2 / 10 | 4 | 5 | retrieval misses the specific audit report; IA-2025-02 is a scanned PDF with no date |
| conflict | 4 / 7 | 1 | 2 | the named procedure is cited instead of the bulletin that overrides it |
| multi_hop | 5 / 8 | 1 | 2 | two linked facts, one of them not retrieved |
| deadline_calc | 5 / 8 | 3 | 3 | no business-day calculator tool |
| decision_detail | 4 / 6 | 1 | 1 | committee minutes from the wrong year |
| document_detail | 19 / 30 | 0 | 5 | a similar document is cited instead of the asked one |
| as_of | 12 / 14 | 1 | 1 | Q049 needs CPS-SOP-211 v3, which only the change feed adds |
| fact | 17 / 20 | 0 | 1 | |
| unanswerable | 7 / 7 | 5 | 7 | correct, but 5 of the 7 refusals came from hitting the step limit |
| **Total** | **75 / 117 (64%)** | **18** | **33** | |

Search alone (no agent, recall@5 of the key citations): **59 of 110** questions have at least one key citation in the top 5; **83 of 176** findable citations are found.

## 2. Before and after each change release

The change feed touches CPS-SOP-211, OB-2026-21, MEMO-2026-11, WI-031 and the legacy DOP-211 copy. We re-ran the **11 questions whose answer key or baseline answer cites one of these documents** against a copy of the DB after each release (`out/eval_r1.db`, `eval_r2.db`, `eval_r3.db`).

✅ cites a key version · ❌ cites the wrong version · 🚫 refused

| Q | as_of | Type | Key | Before | After r01 | After r02 | After r03 |
|---|---|---|---|---|---|---|---|
| Q002 | 2026-11-23 | fact | CPS-SOP-211 v2, … | ✅ | ✅ | ✅ | ✅ |
| Q020 | 2026-11-23 | fact | CPS-SOP-211 v2 | ✅ | ✅ | ✅ | ✅ |
| Q030 | 2019-06-15 | as_of | DOP-211 v1 | ✅ | 🚫 | 🚫 | 🚫 |
| Q031 | 2020-11-16 | as_of | WI-031 v1, … | ✅ | ✅ | ✅ | ✅ |
| Q046 | 2024-05-01 | as_of | CPS-SOP-211 v2, MEMO-2025-01 v1 | 🚫 | 🚫 | 🚫 | 🚫 |
| Q048 | 2026-11-26 | as_of | CPS-SOP-211 v2, EML-014 v1, … | ✅ | ❌ | ❌ | ❌ |
| **Q049** | 2026-12-02 | as_of | **CPS-SOP-211 v3, OB-2026-21 v3** | ❌ | ❌ | ❌ | **✅** |
| Q057 | 2026-11-23 | conflict | CPS-SOP-211 v2, … | ✅ | 🚫 | ✅ | ✅ |
| Q062 | 2026-11-23 | multi_hop | CPS-SOP-211 v2 | ✅ | ✅ | ✅ | ✅ |
| Q064 | 2026-11-23 | multi_hop | CPS-SOP-211 v2 | ✅ | ✅ | ✅ | ✅ |
| Q071 | 2026-11-23 | multi_hop | MEMO-2026-11 v1 | 🚫 | 🚫 | 🚫 | 🚫 |
| **Total** | | | | **8 / 11** | **5 / 11** | **6 / 11** | **7 / 11** |

What changed and why:

- **Q049 follows the releases.** *As of December 2, 2026, what is the auto-provisional credit threshold for debit card claims?* The answer is $500 in every run, but the citation moves with the feed: OB-2026-21 **v1** after release 01, **v2** after release 02, **v3** after release 03. Only the final state matches the key (which also cites CPS-SOP-211 v3). This is the change feed working as intended: the same question gives a different, dated answer after each release.
- **Q048 is a real regression caused by the change feed** (failure 1).
- **Q030 and Q057 are noise, not the change feed.** Their top-5 search results are identical before and after; the agent looped (Q030) or produced a quote that failed the check (Q057) in that single run.
- The other 6 questions are asked before 2026-11-25 or about older versions, and stay the same, which shows the releases did not change history.

Search alone after all three releases: 179 findable citations (+3, the new versions), 82 found (Q049 +1, Q048 −2).

## 3. Five failures we analysed

### 1. Q048: an announcement crowds out the rule in force

*As of November 26, 2026, what is the auto-provisional credit threshold for debit card claims?* Before the change feed the answer cited CPS-SOP-211 v2, which is correct: the threshold rises from $250 to $500 only on 2026-12-01. After the change feed the agent answers **"$500"**, which is wrong for 11-26. After release 01, bulletin OB-2026-21 v1 (in force from 2026-11-25) announces the future change. **All five search hits are chunks of that bulletin**, so CPS-SOP-211 v2 and EML-014 drop out of the top 5 and the agent cites the bulletin.
**Cause:** vector search ranks the newest, most on-topic document first, with no limit per document. **Fix to try:** at most 2 chunks per document in the top k, and a prompt rule that an announcement of a future change does not replace the rule in force on the as-of date.

### 2. Q054: the named procedure beats the document that overrides it

*CPS-SOP-230 says notices are mailed within 3 business days. Is that still how we send them?* The agent answered "Yes" from CPS-SOP-230. The key cites ops bulletin **OB-2024-11** and EML-012, which changed the practice. The question names the procedure, so search returns it first and the agent stops there.
**Cause:** Design_Notes rule 4 (time first, then authority; a later bulletin overrides) is not in the agent's prompt. **Fix:** add the rule to the system prompt and ask the agent to search for later changes before confirming a named document.

### 3. Q071: the as-of date excludes the answer

*Which document retired WI-031, and why?* asked as of **2026-11-23**. The answer is MEMO-2026-11, which is only in force from **2026-11-27**, so the as-of filter hides it and the agent refuses (in all four runs).
**Cause:** a strict as-of filter is right for "what is the rule on date X", but this question asks about an event after its own date. **Fix to try:** let the agent search without a date (the tool already accepts an `as_of` override) when the question asks about a change rather than a rule.

### 4. Database questions: 0 / 7

*Was provisional credit on case HL-2021-005253 posted within the Regulation E deadline?* The answer needs the case's dates from the case database plus the deadline from POL-001. The agent only has policy search, so it refuses ("I cannot answer … for the specific case").
**Cause:** the `query_cases` tool (read-only SQL on the case DB) was cut for time. **Fix:** add the tool; this is the largest single gain left (7 questions).

### 5. Loops and run-to-run variance

18 of 117 baseline questions hit the 20-step limit: 5 of them are unanswerable questions where the agent kept searching instead of refusing, and Q030 passed in the baseline but looped in all three later runs with the same search results.
**Cause:** the prompt says to refuse when the documents do not cover the question but not when to stop searching. **Fix:** refuse after 2 to 3 searches that find nothing relevant. Until then, single-run differences of 1 to 2 questions should not be read as real changes.

## 4. Iteration: conflict and refusal rules in the prompt

After the failure analysis we added the agent rules from Design_Notes rule 18 to the system prompt: an announced change does not apply before its effective date; date first, then authority (Law > Policy > Standard > Procedure > Work instruction); when a question names a document, search once more for later memos or bulletins; refuse after 2 to 3 searches that find nothing relevant; quote one complete sentence; in a conflict, name the source followed and why.

We checked it on the 7 questions it targets before any full re-run (`submission/runs/05_prompt_check.jsonl`, Haiku, DB after all releases):

| Q | Type | Before | With the rules | What happened |
|---|---|---|---|---|
| Q058 | conflict | 🚫 loop | **✅** | Cites CPS-SOP-208 and POL-001 v4 and says why the old rule no longer applies. |
| Q048 | as_of | ❌ | ❌ | Still "$500" as of 11-26: all 5 search hits are the bulletin, so no passage of the rule in force reaches the agent. |
| Q054 | conflict | ❌ | ❌ | Still confirms CPS-SOP-230. The agent did not run the extra search, although a query like "ops bulletin change to notice mailing method" returns OB-2024-11 first. |
| Q060 | conflict | 🚫 | 🚫 | Quotes still fail the word-for-word check. |
| Q072, Q073 | unanswerable | ✅ by loop | ✅ by loop | The stop-after-2-to-3-searches rule was not followed. |
| Q081 | unanswerable | ✅ | ✅ by loop | Same score; the refusal now comes from the step limit (run-to-run variance). |

**Result: 1 of the 4 targeted misses fixed (Q058).** The rules help when the right passage is already in the results. They did not make Haiku run an extra search or stop searching early, and they cannot help when search never returns the right passage (Q048). The remaining gains are in retrieval and tools, not prompt wording. We kept the prompt (no score lost) and did not spend a full 117-question re-run on a change of about one question, which is within single-run noise.

We also tried the same 7 questions on Sonnet 5.5. The API rejected the request (`tool_choice: type "tool" and "any" are not supported for this model`): the agent gets its structured `Prediction` through LangChain's `ToolStrategy`, which forces a tool call, and Sonnet 5.5 does not accept that. Using Sonnet needs a different structured-output strategy (next steps).

## 5. Final run

Same 117 questions on Haiku, after everything above plus: the change feed applied, the DB rebuilt with full version lineage, at most 2 chunks per document in search, the prompt rules, and three new tools (`get_case`, `count_days`, `add_days`). It took three steps; each later step re-ran only the questions it targets, the other lines are unchanged:

| Step | File | Score | Loops |
|---|---|---|---|
| a. Full run | `runs/06_final_haiku.jsonl` | 73 / 117 | 19 |
| b. Quote-check fix, 13 questions re-run | `runs/07_final_fixed.jsonl` | 77 / 117 | 20 |
| c. Search cap, 20 looped questions re-run | `runs/08_search_cap.jsonl` (= `predictions.jsonl`) | **81 / 117** | **0** |

**b. A bug in the quote check.** 13 answers were refused by the quote check (8 in the baseline). In Q094 the answer was right ("13 business days … not within the deadline"), but the citation's `doc_id` was `"DOP-211 v1"`: the model copied the version from the search header line, so the check found no such document and turned a correct answer into a refusal. Fix: the quote check reads a `doc_id` that ends with its own version (`"DOP-211 v1"` with version 1) as `"DOP-211"`.

**c. The search cap.** The prompt rule "refuse after 2 to 3 searches" did not stop Haiku (section 4), so the limit moved into code: LangChain's `ToolCallLimitMiddleware` allows at most 4 `search_policies` calls per question; a further call is blocked with a message and the agent must answer or refuse. Of the 20 looped questions, 8 are now correct: the 4 unanswerable ones are refused on purpose ("Policy does not cover …") instead of by the step limit, and Q043, Q060, Q149 and Q170 are answered from what the first searches found. The report_detail questions are now refused instead of looping: their audit report is not found by search (next steps).

| Question type | Baseline | Final | Refused (final) |
|---|---|---|---|
| document_detail | 19 / 30 | 22 / 30 | 1 |
| fact | 17 / 20 | 19 / 20 | 0 |
| as_of | 12 / 14 | 10 / 14 | 2 |
| report_detail | 2 / 10 | 1 / 10 | 6 |
| multi_hop | 5 / 8 | 6 / 8 | 1 |
| deadline_calc | 5 / 8 | 6 / 8 | 2 |
| conflict | 4 / 7 | 6 / 7 | 0 |
| unanswerable | 7 / 7 | 7 / 7 | 7 |
| database | 0 / 7 | 0 / 7 | 0 |
| decision_detail | 4 / 6 | 4 / 6 | 0 |
| **Total** | **75 / 117 (64%)** | **81 / 117 (69%)** | **19** |

Loops: 18 in the baseline, **0** in the final run.

Gained: Q007, Q026, **Q049** (change feed), **Q054** and **Q060** (conflict rules), Q068, **Q082** (day tools), Q134, Q147, Q149, Q161. Lost: Q030, Q033, Q048, Q135, Q146.

What the numbers hide:

- **Database questions: 0 / 7 by the proxy, 6 / 7 right by the answer.** With `get_case` and `count_days` the agent now reads the case and counts the days: Q094 "No, 13 business days", Q095 "No, 11", Q097 "Yes, 8", Q098 "Yes, 5", Q100 "a Fedwire transfer, not Reg E", Q103 "86 days, not timely" all match the key. They cite the procedure in force (DOP-211 v1) or Reg E instead of the key's POL-001 version, so the proxy marks them wrong. Q101 is wrong: it misses the 20-day period for a new account.
- **The as_of losses are the model's choice, not search.** For Q048 the rule in force (CPS-SOP-211 v2, $250) is now in the top 5, but Haiku still answers from the bulletin that announces $500 for a later date; Q033's top hit is the right DOP-201 v1, but the agent cites POL-009 from a later search.
- **report_detail (1 / 10) is a retrieval problem:** the audit and QA reports are often not in the search results, and one (IA-2025-02) is a scanned PDF with no text.
- One run per configuration: single-question changes can be noise, but 0 loops and the database answers are clear effects.

### Citation quality and refusal quality

Computed from the same runs (no API calls). "Key" = the answer key's `(doc_id, version)` citations.

| Measure | Baseline | Final |
|---|---|---|
| Citations that match a key `(doc_id, version)` | 98 / 137 (72%) | 113 / 166 (68%) |
| Right document, wrong version | 1 (1%) | 1 (1%) |
| Another document (often a related procedure or bulletin, e.g. DOP-211 instead of POL-001 for the database questions) | 38 (28%) | 52 (31%) |
| Answers where **every** citation is in the key | 56 / 84 | 62 / 98 |
| Every quote word for word in the cited version | 100% (checked in code; failing quotes are dropped) | 100% |
| Unanswerable questions refused | 7 / 7 | 7 / 7 (now on purpose, not by the step limit) |
| Unanswerable questions answered anyway | 0 | 0 |
| Answerable questions refused | 26 / 110 | **12 / 110** |

The version is almost never wrong (1 citation in each run): the as-of filter does its job. Most citation misses are a different document that says the same thing, typically the procedure instead of the policy it implements. Over-refusal more than halved (26 → 12), mostly from the quote-check fix and the search cap.

### After the final run: document graph check

The document graph and its `related_documents` tool were added after the final run, so `predictions.jsonl` (run 08) does not use them. A check on 6 conflict and as_of questions (`runs/09_graph_check.jsonl`, Haiku):

| Q | Final run | With the graph tool | What happened |
|---|---|---|---|
| Q046 | ❌ | ❌ | step limit |
| Q048 | ❌ | ❌ | still cites the bulletin that announces $500 |
| Q054 | ✅ | ✅ | cites CPS-SOP-230 and the overriding OB-2024-11 |
| Q057 | ✅ | ❌ | step limit |
| Q058 | ❌ | ✅ | cites CPS-SOP-208 and the later terms |
| Q071 | ❌ | ❌ | names the wrong retiring documents |

Same score (2 / 6), but two questions hit the step limit again: the search cap limits `search_policies` only, and the agent spent its steps on `related_documents`. Fix applied after this check: `related_documents` is now capped at 2 calls per question (`MAX_GRAPH_CALLS`), the same way as search. The capped version has not been re-run; a full run with the graph is the next step.

### Tried after the final run: cite the policy, not only the procedure

For the database questions the agent reaches the right conclusion but cites the procedure (DOP-211 v1) instead of the policy the key expects (POL-001 v2). A prompt rule to also cite the higher-authority document was checked on 10 questions (`runs/10_authority_check.jsonl`): 3 / 10 before and after, no regressions. The cause is retrieval: POL-001 v2 contains the exact sentence, but vector search ranks DOP-211 above it even for the query "POL-001 provisional credit". The rule was dropped; keyword search (below) is the fix to try.

## 6. Not done and next steps

| Item | Expected effect |
|---|---|
| ~~Case lookup and business-day tools~~ | done after this report's baseline: `get_case`, `count_days`, `add_days` (see section 5) |
| `query_cases` (read-only SQL across cases) | deferred: no public question needs counts or lists across cases |
| ~~Stop rule in code~~ (done: at most 4 searches, section 5); the extra search for later memos/bulletins when a document is named is still prompt-only | Q048-type choices |
| ~~Max chunks per document~~ (done: 2 per document, Q048 fixed in search); keyword search with rank fusion | Q048, report_detail and document_detail retrieval |
| Structured output that Sonnet 5.5 accepts (native structured output instead of a forced tool call), then a final run on Sonnet | all types; not run |
