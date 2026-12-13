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

## 5. Not done and next steps

| Item | Expected effect |
|---|---|
| `query_cases` tool | database questions (0 / 7) |
| Business-day calculator tool | deadline_calc (5 / 8) |
| Enforce the extra search and the stop rule in code instead of the prompt (e.g. a second search for later memos/bulletins when a document is named; a lower step limit with a proper "not covered" answer) | Q054, the 18 loops |
| Max chunks per document, keyword search with rank fusion | Q048, report_detail and document_detail retrieval |
| Structured output that Sonnet 5.5 accepts (native structured output instead of a forced tool call), then a final run on Sonnet | all types; not run |
