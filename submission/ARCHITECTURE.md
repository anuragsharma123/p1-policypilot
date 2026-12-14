# PolicyPilot Architecture

An agentic RAG with dated, versioned retrieval for a bank's disputes team that answers policy based questions asked. Cites the exact document and word to word quotes  justifying its reason for the answer. It also refuses to answer when the documents don't cover the question (after 2–3 searches). 

### Design Diagram
```mermaid
---
title: PolicyPilot
---

flowchart TB
    subgraph Entry
        CLI[/"CLI - Entry Point"/]
    end    
    subgraph Sources
        Law["Law/Regulations<br/>data/real/regulations/"]        
        Corpus["Corpus<br/>data/corpus/(document files)"]
        ChangeFeed["ChangeFeed(Events)<br/>changes/release-*/"]
        Registry["Registry<br/>data/registry/dms_export.csv"]
        CaseDB[("Bank DB <br/>data/db/**<br/> customer , case , dispute, holidays")]
    end
    
    subgraph Ingest["Ingestion Pipeline (M1)"]
        Walk["Walk through files (SHA256)<br/>Corpus , Law , Releases"] 
        Classify["Classify by Path <br/>Rule 7"]
        ReadHeader["Read Header per format <br/>docx, pdf, md, html, eml ( xlsx, pptx: No Reader)"]
        Normalize["Normalize Data<br/>Dates, Version numbers, Key Aliases"]
        Reconcile["Source of Truth<br/>change feed > header > registry. Supersedes claim"] 
        LinkVersions["Link Versions <br/> Doc type, Valid_to , versions(supersedes)<br/>match files -> versions (Rule 11)"]
    end

    subgraph Store
        KnowledgeDB[("Reconciled Data From M1 and M2 <br/> eg. physical_file, document, versions (M1), chunks(+vectors) (M2), recon_log and runs")]
    end

    subgraph Changes["Change Processing (M5)"]
        ChangeProcessor["Change Processor <br/>Upsert, Retire, Delete"]
    end      

    subgraph Processing
        Ingest[/"Ingest"/]
        Ask[/"Ask"/]
    end

    subgraph AgentFlow["Agentic Flow (M3)"]
        Questions["Question + as_of"]
        CreateAgent["create_agent, Haiku/Sonnet"]
        Tools["search_policies<br>get_case<br>count_days / add_days<br>related_documents<br>query_cases (deferred)"]
        QuoteCheck("Prediction → quote check vs cited version")
        Predictions[/predictions.jsonl/]
    end

    Quarantine[/"quarantine + review"/]
    ReconLog[/"reconciliation log"/]
    ChunkEmbed["Chunks + Vectors (M2)<br/> read body → blocks → chunk at a heading or ~300 words → embed heading path + text"]
    Output[/changes_applied.md/]
      

    CLI --> Ingest
    CLI --> Ask
    Ingest --> Walk
    Ask --> Questions
    Ingest --> ChangeProcessor
    Corpus --> Walk
    Law --> Walk
    Walk --> Classify
    Classify --> ReadHeader
    ReadHeader --> Normalize
    Normalize --> Reconcile
    Reconcile --> LinkVersions
    Reconcile --> ReconLog
    Classify --> |unknown| Quarantine
    Registry --> Reconcile
    LinkVersions --> KnowledgeDB
    KnowledgeDB -->|versions| ChunkEmbed
    ChunkEmbed -->|chunks| KnowledgeDB
    ChangeFeed --> ChangeProcessor
    ChangeProcessor --> |upsert files| Walk
    ChangeProcessor --> |events dates| Reconcile
    ChangeProcessor --> |Retire/Delete| KnowledgeDB
    ChangeProcessor --> |recon_log, event_id| ReconLog
    ChangeProcessor --> |".md file output"| Output
    Questions --> CreateAgent
    CreateAgent <--> |loop: call tool, get result| Tools   
    Tools       --> |search_policies: in-force chunks| KnowledgeDB
    Tools       --> |"get_case: case, transaction, events (read-only)"| CaseDB
    Tools       --> |"count_days / add_days: holidays table"| CaseDB
    CreateAgent       --> |final Prediction| QuoteCheck
    QuoteCheck  --> |read the cited version's chunks| KnowledgeDB  
    QuoteCheck  --> Predictions
```

### Example trace: CPS-SOP-211 v1 through the pipeline

***identify -> extract → clean → decide → connect***

- <b>Walk</b> -> all the files with SHA256 (find where CPS-SOP-211 sits : sharepoint/Disputes Ops Library/Procedures/_Versions/CPS-SOP-211 Provisional Credit v1.docx)

- <b>Classify</b> -> Identify the known and unknown path (Is official doc or not). 

- <b>ReadHeader</b> -> Parse Each file to fetch its meta info (Document ID CPS-SOP-211, Version 1.0, Effective Date 2023-06-05, Replaces DOP-211)

- <b>Normalize</b> -> save all data in similar format (date format, version number format)

- <b>Reconcile</b> -> for one version picks its final value from ingestion(version 1, effective 2023-06-05 (agrees with the header, so nothing to log)).

- <b>Link Version</b> -> Update all the right data like each files version , valid_to which would next version valid from , makes the supersede claim to right file. Here supersedes_version_id → DOP-211 v2; DOP-211 v2 valid_to = 2023-06-05.       

DOP-xxx → CPS-SOP-xxx link comes from the CPS-SOP header field Replaces (present on all 37 CPS-SOP files). LinkVersions links to the latest version of the replaced doc_id. 

### Components

- <b>Body + chunks </b> -> One piece of a document's body text, in reading order. Headings, para, list , table row . Chunks are content between two headings or Max 300 words. These are exact text of the documents . One heading can spread across multiple chunks

- <b>Embeddings </b> -> Used Fastembed with snowflake-arctic-embed-s.Each vector is 384 float32 values (1,536 bytes), in input order. Embed chunk texts are prefixed with heading ("heading path + text") for storage, one BLOB each in SQLite

- <b> As-of search </b> -> Return top 5 in-force chunks closest in meaning to the question. Every version in force on as_of. valid_from <= as_of < valid_to, with a NULL valid_to meaning still in force. It filters by date first, then vector search the text.

- <b> Agent </b> -> The PolicyPilot agent that answers with five tools: search_policies (policy text in force on as_of), related_documents (links to and from a document in force on as_of, from the document graph), get_case (one case with its disputed transaction and events, read-only), count_days and add_days (business or calendar days, with the federal holidays from the case DB; the agent never counts days itself). query_cases (free SQL over the case DB) is deferred: no public question needs it. The agent reads the question's as_of date from QuestionContext, and must return a Prediction; ToolStrategy sends a validation error back to the model so it retries instead of the run failing. The system prompt contains the instructions that agent needs to follow.
    - an announced change doesn't apply before its effective date
    - date first, then authority (Law > Policy > Standard > Procedure > WI/JA)
    - when a question names a document, search once more for later memos and bulletins
    - search at most 4 times, then answer or refuse; this one is also enforced in code (ToolCallLimitMiddleware blocks a 5th search; related_documents is capped at 2 calls)
    - quote one complete sentence; in a conflict, name the source and the reason

- <b> Quote check </b> -> Component that ensures that every quote is word to word in the Agent answer (Prediction). Failed quotes are dropped; if none are left, the answer becomes a refusal.

- <b> Change feed </b> -> Apply every release in order. Every type of event UPSERT / RETIRE / DELETE is handled. Event wins over header. Logs it as one change_feed run. Each logs notes which event action caused the change. The result is pushed to changes_applied.md. If the release introduces a new file with out version change, its sha256 values differs and its reported in logs. The feed is skipped. If the version changes, the original file's deleted on is marked on as effective date of the action. For a retired file to its valid_to is marked to the effective date. If a file is deleted then its chunk are dropped and its deleted is set to effective_date.

- <b> Eval runner </b> -> Answer up to n questions at a time from question_public.jsonl and append one line each to output file. db_path is used for the quote check and the agent's search tool. An agent loop (GraphRecursionError) is written as a refusal and the batch goes on with next set of n question with a human OK (cost control).

- <b> CLI </b> -> Entry point of the system. Ingestion(policypilot ingest) and Agentic Question answer rounds(policypilot ask) starts from here. 



### Data Models

Relationships are the foreign keys below; links between documents found in the text are in the `links` table (see "Graph schema").

```mermaid
---
title: Data model (tables are nodes, foreign keys are edges)
---
erDiagram
    document {
        TEXT doc_id PK
        TEXT title
        TEXT type
    }
    versions {
        TEXT version_id PK
        TEXT doc_id FK "UK with version"
        INTEGER version "UK with doc_id"
        DATE valid_from
        DATE valid_to
        TEXT owner
        TEXT content_file_id FK
        TEXT supersedes_version_id FK
    }
    physical_file {
        TEXT file_id PK
        TEXT file_path "UK while deleted_on IS NULL"
        TEXT sha256
        DATE deleted_on
        TEXT source_system
        BOOLEAN is_official
        TEXT version_id FK
    }
    chunks {
        INTEGER chunk_id PK
        TEXT version_id FK "UK with seq"
        INTEGER seq "UK with version_id"
        TEXT heading
        TEXT text
        BLOB embedding
    }
    runs {
        INTEGER run_id PK
        DATE started_at
        TEXT kind
    }
    recon_log {
        INTEGER log_id PK
        INTEGER run_id FK
        TEXT step
        TEXT path
        TEXT field
        TEXT header_value
        TEXT registry_value
        TEXT chosen
        TEXT reason
        TIMESTAMP logged_at
        TEXT event_id "not a FK"
    }
    change_event {
        TEXT event_id "in changes/release-*/events.jsonl, not a table"
    }

    document ||--o{ versions : "doc_id"
    versions |o--o| versions : "supersedes_version_id"
    versions }o--o| physical_file : "content_file_id"
    versions |o--o{ physical_file : "version_id"
    versions ||--o{ chunks : "version_id"
    runs ||--o{ recon_log : "run_id"
    change_event |o..o{ recon_log : "event_id"
```

Reading the lines: `||` exactly one, `|o` zero or one, `o{` zero or more. The dotted line is a reference by value, not a foreign key: `event_id` points to an event in the release files.

| Table | What it holds |
|---|---|
| `document` | Logical identity of a document, using the names the bank uses. One row per doc_id, stable across versions and file moves. |
| `versions` | One row per version of a document, with its validity window (`valid_from`, `valid_to`) so search can check whether it is in force on a question's as_of date. `supersedes_version_id` links a version to the one it replaces, also across renames (DOP-211 → CPS-SOP-211). |
| `physical_file` | One row per file. One doc_id can have many files; the path decides the source system and whether the file is official. A replaced or deleted file keeps its row with `deleted_on` set, so `file_path` is unique only among live files. |
| `chunks` | The searchable text of each version, cut at headings or about 300 words, unchanged so quotes can be checked word for word, with a 384-dim embedding. |
| `runs` | One row per load of the DB: the baseline ingest or a change-feed run. |
| `recon_log` | Audit trail of every decision made while loading data: header vs registry vs change feed values, defaults, replaced files, skipped events. `event_id` names the change event behind a row. |

Full column definitions: Design_Notes (section "System Architecture") and `src/policypilot/store/schema.sql`.


### Graph schema

The knowledge graph lives in the same SQLite DB. Nodes are documents, versions and regulation sections; edges are either structural (foreign keys, set at ingest and by the change feed) or found in the text: the `links` table, filled by a rule-based parser that looks for document ids and regulation section numbers in each version's chunks. Why rule-based and not an LLM-built graph such as LightRAG is explained in "Design choices: why not LightRAG" below.

```mermaid
flowchart LR
    Doc["document<br/>(doc_id)"] -->|has version| Ver["versions<br/>(doc_id, version,<br/>valid_from, valid_to)"]
    Ver -->|supersedes| Ver
    Ver -->|has chunk| Chunk["chunks"]
    File["physical_file"] -->|copy of| Ver
    Ver -->|"links: supersedes / retires /<br/>changes / mentions"| Doc
    Ver -->|"links: cites_regulation"| Reg["document type law<br/>REG-E-1005.11, REG-Z-1026.13"]
```

| Edge | From → to | Where it comes from | Count (final DB) |
|---|---|---|---|
| has version | document → version | ingest | 491 versions |
| supersedes (lineage) | version → previous version, also across renames (DOP-211 v2 → CPS-SOP-211 v1) | headers, version order, change feed | 213 |
| copy of | file → version | ingest | |
| supersedes / retires / changes | version → document | `links`: a doc_id in a sentence with a change verb (supersede, replace / retire, rescind / override, amend, update, supplement) | ~630 |
| mentions | version → document | `links`: a doc_id with no change verb | ~4,965 |
| cites_regulation | version → regulation section | `links`: "1005.11", "12 CFR 1026.13" → REG-E-1005.11, REG-Z-1026.13 | 20 |

**Why edges start at a version.** A link belongs to the version whose text contains it, so the as-of filter applies to the graph too: on 2026-11-26 CPS-SOP-211 is "changed by" OB-2026-21 v1, and on 2026-11-20 (before the bulletin) it is not. The graph is temporal without a separate graph store.

**How the agent uses it.** The `related_documents(doc_id)` tool returns, for the question's date, the documents in force that change, supersede or retire it, how many mention it, which regulation sections it cites, and which documents cite a regulation section. It is a lead: the agent still reads and quotes the linked document through `search_policies`.

**Limits.** Links come from explicit ids and section numbers only ("Regulation E" without a section is not linked). The kind is set per sentence, so two ids in one sentence get the same kind, and a request such as "please update the job aid" counts as a change. Built by `src/policypilot/ingest/graph.py`, rebuilt at the end of every `ingest` and `changes` run.

### Versions and dates

Every answer depends on which version was in force on the question's as_of date. The rules are in Design_Notes; this is how the system applies them.

| Topic | How it works | Rule |
|---|---|---|
| Where a value comes from | Change feed > file header > registry. When sources disagree, the higher one wins and the difference is written to `recon_log`. A missing version defaults to 1; a missing date is never defaulted. | Design_Notes 1 |
| Which date | The **effective** date, not the last-modified date. JA-114 v2: the registry's last_modified is 2021-09-27, the file says effective 2021-09-01. | 2 |
| In force | A version is in force on a date when `valid_from <= as_of < valid_to`. A NULL `valid_to` means still open. A NULL `valid_from` means never in force (IA-2025-02 v1, a scanned report with no date). | 3 |
| Search | The as-of filter runs **before** the vector search, so a superseded or not-yet-effective version can never be returned or cited. | 3 |
| Version chain | Each version's `valid_to` is the next version's `valid_from`. `supersedes_version_id` links them, also across renames: DOP-211 v2 [2021-09-01 → 2023-06-05) is replaced by CPS-SOP-211 v1. | 3, 10 |
| Future versions | A version can be loaded before it starts. CPS-SOP-211 v3 is in the DB from release 01 but is only in force from 2026-12-01; until then v2 answers. | 3 |
| UPSERT | Adds the new version, file and chunks; closes the version it supersedes (`valid_to` = the event's `effective_from`). The event's values win over the file header. | 1, 5 |
| Replaced file | When a new file arrives at a path that already has a live file, the old row gets `deleted_on` and is kept for history (option B). | 5 |
| RETIRE | Sets `valid_to` = `effective_from`. Chunks and files stay; the as-of filter hides the version from that date. WI-031 v1: [2020-05-01 → 2026-11-27). | 5 |
| DELETE | Sets `deleted_on` on the live file and drops its version's chunks: only the metadata stays. | 5 |
| Re-applied event | Same version again: skipped if the file's sha256 matches, flagged "needs review" if it differs. A file whose sha256 differs from the event is skipped. | 1, 5 |
| Announced change | A document in force that **announces** a later change does not change the answer before that later date. The filter cannot see this (the date is in the text), so it is a rule in the agent's prompt. | intro, 18 |

**Worked example: OB-2026-21 across three releases** (from `submission/changes_applied.md`)

| After release | Version | In force | Effect on CPS-SOP-211 |
|---|---|---|---|
| 01 (2026-11-25) | v1 | 2026-11-25 → 2026-11-27 | v3 added, in force from 2026-12-01; v2 closed at 2026-12-01 |
| 02 (2026-11-27) | v2 | 2026-11-27 → 2026-11-28 | — |
| 03 (2026-11-28) | v3 | 2026-11-28 → open | — |

So Q049 (as of 2026-12-02) cites OB-2026-21 v1, v2 or v3 depending on which releases have been applied, while a question as of 2026-11-23 still gets CPS-SOP-211 v2. See EVAL_REPORT section 2.

### Design choices: why not LightRAG

PolicyPilot is not LightRAG or a GraphRAG system. It is an **agentic RAG with as-of filtering over versioned documents**: the agent decides which tools to call, and every search only sees the versions in force on the question's date.

**What LightRAG does.** An LLM reads every chunk and extracts entities and relationships (e.g. "provisional credit" → *required by* → "Reg E 1005.11"). These are stored as a knowledge graph next to a vector index. Retrieval works on two levels: specific entities and their neighbours, and broad themes. New documents are extracted and merged into the same graph.

**Why that does not fit this problem.** Every question here is "what was the rule **on this date**", and the grader checks the exact `(doc_id, version)` and quote. A merged entity graph has no versions or effective dates, so the rule from 2019 and the rule from 2026 end up as the same node.

| | LightRAG | PolicyPilot |
|---|---|---|
| Unit of knowledge | entities and relations | document **versions** with `valid_from` / `valid_to` |
| Time and versions | none: one merged graph, old and new rules mix | core: as-of filter **before** retrieval |
| Citation | the passages the answer was built from | exact `(doc_id, version)` + word-for-word quote, checked in code |
| Ingest | one LLM call per chunk (~8,000 here), non-deterministic | local and deterministic: rebuilds the same DB in ~4 min, no API cost |
| Changes | extract and merge into the graph | change feed: UPSERT / RETIRE / DELETE with history and a `recon_log` audit trail |
| Strength | connecting concepts across many documents | compliance answers for a given date |

**Own logic vs off the shelf.** The domain logic is written for this project: format readers, header normalization, registry reconciliation, versions and dates, the change feed, chunking, as-of retrieval, the quote check and the agent tools (case lookup, business-day counting). Generic parts are off the shelf: fastembed with `snowflake-arctic-embed-s` for embeddings, LangChain `create_agent` for the agent loop, SQLite for storage.

**Graph options considered** (links between documents, e.g. a bulletin that overrides a procedure):

| Option | How | Trade-off |
|---|---|---|
| A. Rule-based links | find doc_id and regulation section mentions in each version's text and label them by the verb in the same sentence (supersedes / retires / changes / mentions / cites_regulation); each edge belongs to a **version**, so the graph is temporal and the as-of filter still applies | **built** (see "Graph schema"); deterministic and free, but only finds explicit ids and section numbers |
| B. LLM entity extraction | an LLM extracts concepts and relations per chunk | finds concepts without ids; ~8,000 calls, non-deterministic, can invent relations |
| C. LightRAG on top | index the corpus a second time with LightRAG | quick to try; a second index with no versions or dates, so its answers cannot be cited by version |

### Tried and dropped

| What | Result | Why dropped or changed |
|---|---|---|
| Claude CLI (`claude -p`) as the model backend with an own JSON tool loop | designed, replaced before coding | LangChain `create_agent` gives the tool loop, retries and structured output; the CLI path would need its own parsing |
| Keyword search (SQLite FTS5) merged with vector search by rank fusion | planned, not built | cut for time; the per-document chunk cap fixed the main crowding case (Q048) first |
| Search without a cap on chunks per document | dropped | a bulletin filled all 5 results (Q048); now at most 2 chunks per document |
| Prompt rules for conflicts and refusals (Design_Notes 18) | kept | fixed 1 of 4 targeted misses (Q058); Haiku does not reliably run the extra search or stop early |
| "Refuse after 2–3 searches" as a prompt rule only | replaced | Haiku ignored it (18–20 loops); now enforced in code with `ToolCallLimitMiddleware` (at most 4 searches): 0 loops, final score 77 → 81 |
| Prompt rule "cite the higher-authority document (policy) too, not only the procedure" | dropped | checked on 10 questions (`runs/10_authority_check.jsonl`): 3 / 10 before and after. The policy chunk (POL-001 v2) holds the exact sentence but vector search ranks the procedure that repeats it (DOP-211) above it even for "POL-001 provisional credit", so the model never sees it: a retrieval problem, not a prompt one |
| Final run on Sonnet 5.5 | dropped | the API rejects the forced tool call that `ToolStrategy` uses for the structured answer |
| `query_cases` (free read-only SQL over the case DB) | deferred | every public database question names a case, so `get_case` covers them; counts and lists across cases have no public question |
| Holiday calendar from `data/real/calendar/` | replaced | the case DB `holidays` table has the same dates (observed days included) and is opened read-only like the case data |
| Graph by LLM extraction or LightRAG (options B, C) | dropped by design | see "Design choices: why not LightRAG" |

### Known gaps

| Gap | Effect | Next step |
|---|---|---|
| No body reader for xlsx and pptx (21 files) | their metadata comes from the registry, but their text is not searchable | add openpyxl / python-pptx readers |
| 7 scanned PDFs have no text; IA-2025-02 also has no date anywhere | not searchable; IA-2025-02 v1 is never in force (Q138) | OCR, and a date from the change feed or a human |
| Strict as-of filter | a question about a later event (Q071: which memo retired WI-031, asked before the memo's date) cannot see the answer | let the agent search without a date when the question asks about a change, not a rule |
| Rules that only live in the prompt | the stop rule is now in code (at most 4 searches, 0 loops), but "search once more for later bulletins" and "an announced change does not apply yet" are still prompt-only; Haiku sometimes ignores them (Q048) | enforce in code: a second search for later memos/bulletins when a document is named |
| Email authority | emails are searched and cited like other documents; an email that changes practice is not ranked against the authority order | give emails their own type in the authority order, or treat them as change events |
| No keyword search | exact ids and terms depend on the embedding alone | FTS5 + rank fusion |
| Sonnet 5.5 not usable with `ToolStrategy` | all runs are on Haiku | `ProviderStrategy` (native structured output) |
| `query_cases` deferred | questions that count or list cases across the database cannot be answered | read-only SELECT tool with a row limit |
| One run per configuration | differences of 1 to 2 questions are within run-to-run noise | repeat runs and report the spread |
| Proxy scoring | our score checks citations, not the wording of the answer | grade answers against the key text |
| No live regulation API tool (eCFR, Federal Register, CFPB) | answers use the regulation versions in `data/real/` only; a rule published after the snapshot is not seen | a tool that fetches the eCFR version for a date, cached as a new REG version |
| Registry status "expired" (2 rows) is not used | the two temporary COVID exception memos (MEMO-2020-04, MEMO-2020-09) have no successor, so they still count as in force today; their end date is only in their text | set `valid_to` from an expiry date in the text, the registry or a change event |
