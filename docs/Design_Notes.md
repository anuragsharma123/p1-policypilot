### Document representation
The bank is governed by a set of policies approved by the board, stored in POL-xx files.
The bank also has standard operating procedures that define how to apply these policies, in CPS-SOP-xx. These were earlier named DOP-xx.
In addition, we have wiki work instructions (WI) that define how to do a particular task, and job aids (JA), which are cheat sheets.
Files can be retired or deleted through the change feed (changes/release-*/events.jsonl).
Memos and bulletins announce a change, and a new version of the procedure puts it into force.

All of the above are governed by federal laws and compliance requirements, which are stored as regulations.
Every case is registered in the DB, storing information about who raised it, when it was raised and resolved, and other metadata about the case.

Here's the diagram, drawn from data/db/schema_postgres.sql in the repo. (Asked Claude to draw it for me.)
                                    ┌──────────────────────┐
                                    │      customers       │  6,500
                                    │ PK customer_id       │
                                    └──────────┬───────────┘
                                               │ 1 : 1..3
                                    ┌──────────▼───────────┐
                                    │       accounts       │  10,853
                                    │ PK account_id        │
                                    │ FK customer_id       │
                                    │    product, opened_date, first_deposit_date
                                    │    statement_cycle_day
                                    └──┬────────┬───────┬──┘
                           1 : 1       │        │ 1 : N │ 1 : N
                 ┌─────────────────────┘        │       └────────────────────┐
       ┌─────────▼─────────┐          ┌─────────▼──────────┐       ┌─────────▼─────────┐
       │       cards       │ 10,853   │    transactions    │249k   │    statements     │ 472k
       │ PK card_id        │◄─────────┤ PK txn_id          │       │ PK statement_id   │
       │ FK account_id     │ N : 0..1 │ FK account_id      │       │ FK account_id     │
       └───────────────────┘          │ FK card_id (NULL   │       │    period_end     │
                                      │    for 1,884: ACH, │       │    sent_date ◄────┼── 60-day notice clock
                                      │    wire, etc.)     │       └───────────────────┘
                                      │    disputed flag ⚠ │
                                      └─────────┬──────────┘
                                                │ 1 : 0..1   (every case has a txn)
  ┌───────────────────┐               ┌─────────▼───────────────────────────────┐
  │     analysts      │ 128           │             dispute_cases               │ 8,182
  │ PK analyst_id     │◄──────────────┤ PK case_id                              │
  │    name, team     │  1 : N        │ FK txn_id                               │
  │    hired_date     │ (assigned_    │ FK account_id   ┐ convenience copies,   │
  │    left_date      │  analyst)     │ FK customer_id  ┘ verified consistent   │
  └─────────▲─────────┘               │ FK assigned_analyst  (one person)       │
            │                         │    assigned_team                        │
            │ ⚠ approved_by           │    approved_by ⚠ "A0090 (Inv. Manager)" │
            │   (9 rows, needs        │    notice_date ◄──── the case's as-of date
            │    parsing)             │    regulation, claim_type, new_account  │
            │                         │    provisional_credit_date, determination_date
            │                         │    procedure_version ═══════════════════╪══► DOCUMENTS
            │                         └──┬──────────────┬───────────────┬───────┘   "DOP-211 v1"
            │                     1 : 3..10      1 : 0..3        1 : 0..1          "CPS-SOP-211 v2"
            │              ┌─────────▼──────┐ ┌──────▼─────────┐ ┌───▼────────────┐
            │              │  case_events   │ │    letters     │ │  chargebacks   │
            │   N : N      │ PK event_id    │ │ PK letter_id   │ │PK chargeback_id│
            └──────────────┤ FK case_id     │ │ FK case_id     │ │ FK case_id     │
             (actor = who  │    actor       │ │    template_id ═╪═╪══► DOCUMENTS   │
              worked on    │    event_type  │ │    template_   │ │    "LTR-03 v2" │
              the case)    │    event_date  │ │    version     │ │    outcome     │
                           └────────────────┘ └────────────────┘ └────────────────┘
                                54,176              13,955              2,737

  ┌───────────────────┐
  │     holidays      │ 145      standalone; input to the business-day deadline tool
  │ date, name        │
  └───────────────────┘

  Legend:  ──► implicit FK (no constraint in the schema; verified 0 orphans)
           ═══► link into the DOCUMENT world (your versions table)
           ⚠  dirty or misleading column (see notes)


The proposed system should help resolve the dispute in a case by providing the right findings from the hundreds of documents present, which would otherwise be prone to wrong references and citations.

### Rules that decide how the agent responds to questions

1. When a piece of information is present in multiple sources, this is the precedence the agent should follow. For example, an effective date may be present in a policy, a change event or a memo. This applies to fields that more than one source provides like valid_from, version, doc_id, title. sha256 is always computed from the file. when ever there is  a mismatch, skip the event, log it, continue the release.
  
Source precedence: Change feed > Header in the file > Registry (if no other option is present). The precedence also applies when two source have a value. Version defaults to 1 if its not present any where (e.g. emails). Dates will not be set a default value if not present at any source (e.g. IA-2025-02). Defaults and missing values are written to the reconciliation log for review.

Example
Change feed:  (effective_from in events.jsonl)   ← CPS-SOP-211 v3: effective_from 2026-12-01 
File header:  ("Effective/Issued: …")            ← POL-001 v3: registry is blank but PDF header says 2022-03-01. 
Registry:     (dms_export.csv)                   ← fallback


2. Always look for the effective date, not the last modified date. We are tracking when a particular document is in force.
Example: JA-114 v2: the registry's last_modified is 2021-09-27, but the file says Effective: 2021-09-01. Using the wrong field shifts its validity window by 26 days.

3. Status is present in the registry, but it may not be the correct state. We calculate the status from valid_from and valid_to with as_of. Every search must accept a question and an as-of date. The resultant output must be top K chunk along with  doc_id, version, heading, seq, text. A version of file is active if valid_from ≤ as_of < valid_to. If valid_to is null, the version is either in force or not yet in force.

Example:
 JA-114 v1 [2018-02-01 ── 2021-09-01)

  asked with as_of 2020-06-01  → in force
  asked with as_of 2026-11-23  → superseded
  asked with as_of 2017-01-01  → not yet in force

4. Time is always essential here: it determines which version is in force, so it takes first precedence in any decision. If there is still a conflict, authority takes precedence. This rule always applies. The order of authority is defined in POL-011.

LAW (Reg E / Reg Z)          ← "required by law… the higher-order requirement controls"
    └─ Policy        (POL)
        └─ Standard  (STD; none in this corpus)
            └─ Procedure  (CPS-SOP, formerly DOP)
                └─ Work instruction / Job aid  (WI, JA)

  Q051 needs both steps:
  - Time removes JA-114 v1 (superseded in 2021).
  - Authority would settle any remaining disagreement. In this case none is left: POL-001 v4, CPS-SOP-201, FAQ-DEB-01 v2 and JA-114 v2 all agree.

5. If a file is retired, its valid_to is the event's effective_from. Delete drops the file's chunks but keeps its file metadata, marking it as deleted. If change event comes of same doc_id and version, we should skip it and log the difference. An UPSERT to a path that already has a live file → the old row gets deleted_on = effective_from, a new row is inserted, and recon_log reason "replaced" (vs "deleted" for DELETE).

Example: RETIRE
WI-031 v1  [ 2020-05-01 ── 2026-11-27)      ← RETIRE sets valid_to = event's effective_from
Example: DELETE file
path:        shared-drive/S_CPS_Disputes/Legacy/Provisional Credit Procedure FINAL.docx
  the event's comment says it is a copy of DOP-211 v2
  deleted_on:  2026-11-27
  reason:      evt_r2_091, MEMO-2026-11

 Example of re-applying the same (doc_id, version):
    same sha → skip, log "already applied"; different sha → skip, log "needs review".
    The sha compared is the one stored for that version's file (live or replaced), not the file now at the path.
    Version present but no file row for it → skip, log "needs review" (something is missing).


6. The as-of date is determined by the intent of the question: it can be when the dispute was filed, or when the statement was sent.
Example:
"Was provisional credit on case HL-2021-005253 posted within the Regulation E deadline?"
Step 1: get the facts from the database

SELECT notice_date, provisional_credit_date, new_account
FROM dispute_cases
WHERE case_id = 'HL-2021-005253';
→ notice_date = 2021-01-12, provisional_credit_date = 2021-02-01, new_account = false

So the customer complained on 12 Jan 2021, and the bank credited the money on 1 Feb 2021.

Step 2: which version of the rule applies?

The bank's handling of this case is judged by the policy in force when the case happened, not today's policy.

Put the case on POL-001's timeline:

2017-03-01      2019-04-01            v3 starts 2022-03-01              2025-01-15        today
    │── v1 ──────────│──────── v2 ──────────│──────── v3 ────────────│──── v4 ────────│
                                ▲      ▲
                        notice 2021-01-12   credit 2021-02-01

Both case dates fall inside v2's window. So the system must retrieve chunks from POL-001 v2, not v4. Even if v4 says nearly the same thing, the citation must be the version that was in force: the grader checks (doc_id, version).

Step 3: apply the rule

POL-001 v2 says: provisional credit within 10 business days of the notice (not a new account).

Count business days from 12 Jan 2021, skipping weekends and holidays. Note that 18 Jan 2021 was Martin Luther King Day. That gives 13 business days to 1 Feb, which is more than 10.

Answer: No, it was late. Cite POL-001 v2.


7. If an unknown path is discovered at run time, the file is quarantined for human review. If a release ever delivers a path under a folder we don't recognize (say teams/…), it should go for human intervention, but the rest of the release continues. For known path please refer to #1 and #5 of Data_Guide.md. From #5 Only regulations/ folder will be used during ingestion. Calendar is a reference tool to calculate business-day deadline. 


8. Facts (e.g. valid_from) are stored in the DB and stay true until the files are scanned again. A derived value, like valid_to, can go stale if its inputs change. A computed value, like the status of a document, depends on the question and its as-of date: if the document is in force on that date, the status is active; it is superseded if a newer version is in force on that date; and it is not yet in force if the as-of date is before the version's valid_from.
  

9. Shared-drive files are not official, but they are searchable. Some cases may require us to refer to those files as unofficial evidence. Files with no doc_id and no date will be kept as files only, no version (e.g. the metrics spreadsheets). 
Example 
 "target_path": "shared-drive/S_CPS_Disputes/Legacy/Provisional Credit Procedure FINAL.docx",
 comment": "Unofficial copy of legacy DOP-211 v2 removed by Records Management (MEMO-2026-11)."


10. DOP-xxx files have been renamed to CPS-SOP-xxx, but that does not mean DOP files should be ignored. They are earlier versions of the same document under a different ID.
Example
  DOP-211 v2      [2021-09-01 ── 2023-06-05)   ← parse it from the SharePoint archive
  CPS-SOP-211 v1  [2023-06-05 ── 2025-01-15)
  CPS-SOP-211 v2  [2025-01-15 ── 2026-12-01)

**(1)

11. If two files map to the same version, always use the official file. If only an unofficial copy exists, flag its chunks as unofficial. If a copy's text differs (sha256 mismatch), it's not the same version; it's a separate unofficial item.

12. Regulations also need to be added as documents. Although they do not have doc_id we can assume and give one like REG-E-1005.11. Some version have identical text like version 2-4 of 1005.11. We should go with the version that was active at the as of time. Only add .md files, versions_index.csv is not needed  because the dates come from each file's front matter. Versions are numbered sequential (1, 2, 3…) per doc_id, in order of version_effective_date. Only chunks of a version is in force are searched.
If a version has no valid_from then its never in force so hence wont be part of search

For example:
 The version with no valid_from is IA-2025-02 v1, an internal audit, not a regulation.                    

13. Searching for a record will a merge effort of a 
  vector search ( compare question vector with every chunk vector) and  keyword search(FTS5 finds the question's words in heading + text). Each chunk gets 1/(60 + rank) from each list where "rank" is the position after sorting each list by its own score, worked out per question. Keep keyword + RRF only if recall is higher than vector-only. All the results should be sorted based on the two points are summed per chunk sorted by the total, and the top k returned   

14. To know the search is working is based on 117 questions  in eval/questions_public.jsonl. The result will contain a chunk that has  the citation quote in the top k. for better output build vector-only first and measure it; add keyword + RRF and measure again.

### Approaching the LLms

15. For each question, the agent receives the question and its as_of date, and decides itself what to look up by calling tools (search_policies, get_case, count_days, add_days). The agent relies Prediction (answer, citations [doc_id, version, quote], reg_refs, refused). Every quote is checked word for word against the cited version in our code, and failures are dropped. Our code changes the answer to refused when every quote fails the check. The agent also quote the complete sentence in the result.

16. LLms calls uses LangChain create_agent with LangGraph runtime. LLm response will be parsed using ToolStrategy(Prediction) with retry on errors. recursion_limit caps the steps. As all questions are independent , there is no point for having a check-pointers. Model anthropic:claude-haiku-4-5-20251001 wil be used for development, anthropic:claude-sonnet-5-5 for the demo and final runs; key in .env (git-ignored)

17. search_policies uses as_of from the run context by default, with an optional as_of argument for "when did it start" questions. The existing case database (read-only) is also used while answering the questions. It holds cases, their disputed transactions and events. Some questions need the date N days after a start date, or the days between two dates, in calendar days or business days.

    Counting rule: day 0 = the start date; business days are Mon–Fri minus the federal holidays in the case DB (2016–2027). Outside that range, refuse instead of guessing.

    The agent never counts days itself; it calls count_days / add_days. The agent has search_policies, get_case, count_days and add_days. Eval runs will be run in bunches of 20 with human in the loop to start the next batch, to control cost. query_cases is deferred (time); no public question needs counts or lists across cases.

18. An announced change does not apply before its effective date. Time take the precedence if there is a conflict , then authority will take precedence. If a question names a document, search once more for later Memo and Bulletin to find if there are any new changes. At most 4 search_policies calls per question, enforced in code (ToolCallLimitMiddleware); further calls are blocked and the agent must answer or refuse. If there is any kind of conflict , name the source and reason for it in the answer.

### System Architecture
Here is how I would design my system to track the files and help answer the questions.

New Database Structure

Table that stores the path of each file. We need this because one doc_id can have many files, and to keep track of any file that needs to be deleted when a new change event is received. A file can be an official document, like a POL, or one on the shared drive. The file path determines the source: PolicyHub, Disputes Ops Library, the wiki or the shared drive. Based on the source, we decide whether it's an official document or not.

CREATE TABLE physical_file(
 file_id uuid PRIMARY KEY
 file_path text         -- Location of the file
 SHA256 text            -- File SHA value to make sure the source is not changed
 deleted_on date        -- if a file is deleted mark it here for metadata purpose
 source_system          -- derived from path at ingestion: PolicyHub,  Disputes Ops Library (SharePoint),OpsWiki, Exchange archive, Shared drive , eCFR, Consumer Compliance Committee 
 is_official boolean    -- derived from source_system at ingestion
 version_id FK to versions, nullable 
file_path is unique among live rows (deleted_on IS NULL)
)

Logical identity of the document, using the terms used in the banking world.
CREATE TABLE document(
    doc_id TEXT PRIMARY KEY  -- `POL-001`, `CPS-SOP-211`, `JA-114`, `WI-031`, `MEMO-2021-08`, `OB-2026-21`, -- `IA-2021-07`, `EML-008`.
    title text         -- Document name
    type ENUM          -- Policy ,Standard, Procedure, Work instruction/Job aid, Memo/Bulletin/Email, Minutes, -- Report, Customer-facing , Training/Reference, Law
)

Table that stores the versions of each document in the document table. It also holds each version's validity window, so it's easy to check whether a version is in force for an as_of use case. valid_from is read from the sources (feed, then header, then registry). If valid_to is null, the version is either in force or not yet in force.

CREATE TABLE versions(
    version_id PRIMARY KEY uuid
    doc_id TEXT FK to document          -- reference to document this version belongs
    version integer                     -- version of the document
    valid_from date                     -- version valid from, fetched in Change feed > Header in the file > Registry
    valid_to date                       -- version valid till, either valid from of the superseding version, event (Retire)effective date ,or null 
    owner text                          -- owner of the version 
    UNIQUE (doc_id, version)            -- cannot repeat doc-id and version again. 
    supersedes_version_id uuid FK to  versions, nullable  -- reference to the older version. doc_id can change , DOP-xxx became CPS-SOP-xxx. null for first version 
    content_file_id FK to physical_file.   -- reference to the actual file. Because some file can be unofficial version in shared drive, it will point to it in case of official one not present 
) 

Now comes the table that stores the chunks generated by the system, with the embedding model converting each one into a vector.
CREATE TABLE chunks(
    chunk_id int PRIMARY KEY
    version_id FK to  versions      -- Reference to the version of which this chunk belongs
    text text                       -- text that has been chunked . **(2)
    heading text                    -- full heading path above the text, e.g. "WI-011 — Calculating business days > Procedure" ('' when the file has no headings, e.g. pdf, eml). It can be same across chunks
    seq int                         -- its the numbering to each text across the version of the file.(**3)
    UNIQUE(version_id, seq),        -- the given chunk will be of unique so that no two chunks in a version share same number
    embedding BLOB                  -- vector value of the text produced by the embedding model. (**4)
)

Storing Reconcile log in DB
 CREATE TABLE recon_log(
    log_id, PRIMARY KEY
    run_id                 -- separates the baseline run from the M5 runs. If its ingestion induced or change feed , or rerun         
    step                   -- holds the ingest step (walk, registry, reconcile or link, change_feed)
    path                   -- file path 
    field                  -- field in action 
    header_value           -- details from  header
    registry_value         -- details from  registry
    chosen                 -- selected one (header or registry or default)
    reason                 -- why chosen
    event_id               -- which change event produced this row; NULL for baseline      
 )

Track run through source_system and change_feed to update the tables
  CREATE TABLE runs(
    run_id          integer PRIMARY KEY, 
    started_at      date,                   -- from when run started
    kind            text                    -- from where 'baseline' or 'change_feed'
  );

**(1) Sharepoint files have _Versions/ and Archive (do not use) folder . THese should also be ingested like others. Their dates should follow rule 1. Also note, Regulations history starts 2017-01-01. Prior to that it should mention , no reference available. Similarly Calendar too references 2017–2027 dates , any date beyond this will be have no reference to follow. 

**(2) - Going with an approach of text between two headers or max of 300 words, so that we have minimum chunks ~8,019 instead of  ~51,000. 
Citations can be a single line paragraph as well. Keeping chunk of this format will directly give the quotes of the citation.
 But if the section is spread across multiple chunks then its context may have partial data. 
 To overcome it the chunks will be prefixed with the full heading path , a summary line like (e.g. WI-011 — Calculating business days > Procedure). 
 The heading path is stored in the heading column and is prefixed to the text only for the embedding. The text will point to the actual para of the document unchanged. 
 Heading and seq combo lets you know where in the version file the text will be. If any question or document requests or refers for a citation it can directly read it with heading + seq.   
 Why the full path and not only the nearest heading: many headings are generic (e.g. "Purpose" in 211 chunks, "Procedure" in 124), which makes those chunks look alike. The path adds the document title, e.g. "WI-011 — Calculating business days > Purpose".

(**3) each bunch of text of chunk get a number and the number will be across the version of the document. para belonging to same header might get sequential number

(**4) Vectors are stored in db as the chucks are of relatable size and has as-of filter and ranking in one query.