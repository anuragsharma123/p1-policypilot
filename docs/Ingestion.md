# Ingestion (M1): functional description

This document describes what the M1 ingestion phase does, step by step, and what it leaves in the database. For the reasons behind the rules, see [Design_Notes.md](Design_Notes.md). For the data folders, see [DATA_GUIDE.md](DATA_GUIDE.md).

## Purpose

Ingestion turns a folder of mixed files (Word, PDF, wiki pages, emails, regulation text) into a clean, versioned record of **which document was in force when**. Later phases (search, agent, evaluation) read only the database. They never read the raw files' metadata again.

At the end of a baseline run the database holds:

- every file found, with its hash and whether it is official
- every document, with its title and type
- every version of every document, with the dates it was in force
- the links between versions, including DOP → CPS-SOP renumbering
- an audit log of every decision taken when sources disagreed or data was missing

## Inputs

| Input | Location | Used for |
|---|---|---|
| Document corpus | `data/corpus/` | 364 files from 6 source systems |
| Regulations | `data/real/regulations/**/*.md` | 132 eCFR section versions (Reg E, Reg Z, Reg CC, …) |
| DMS registry | `data/registry/dms_export.csv` | fills gaps in file headers (doc_id, version, date, owner, title) |

Only the `.md` files under `data/real` are ingested. `versions_index.csv` and the other reference data under `data/real` (calendar, case data, …) are not ingested as documents. The walk reports those 87 paths as quarantine, and the pipeline ignores them.

## Pipeline overview

```mermaid
flowchart LR
    A[walk] --> B[attach_headers]
    B --> C[normalize]
    C --> D[reconcile<br/>+ registry]
    D --> E[number_regulations]
    E --> F[group_versions]
    F --> G[add_valid_to]
    G --> H[link_supersedes]
    H --> I[(load into SQLite)]
    D -. recon log .-> I
```

`run_baseline()` in `ingest/pipeline.py` runs steps 1–8 in memory and returns three lists: files, versions and recon log entries. `load()` in `store/load.py` then writes them to SQLite in a single transaction.

## Steps

### 1. Walk and classify (`ingest/walk.py`)

- Lists every file under a data root (sorted, hidden files skipped).
- Computes a **sha256** of each file, so a changed source can be detected later.
- Maps the path to a **source system** by longest matching folder prefix, which also decides `is_official`:

| Folder | Source system | Official |
|---|---|---|
| `policy-portal` | PolicyHub | yes |
| `sharepoint/Disputes Ops Library` | Disputes Ops Library | yes |
| `sharepoint/Consumer Compliance Committee` | Consumer Compliance Committee | yes |
| `wiki/OpsWiki` | OpsWiki | yes |
| `email` | Exchange archive | yes (open question, see below) |
| `shared-drive` | Shared drive | **no** |
| `regulations` | eCFR | yes |

- A path that matches no folder is **quarantined** (returned separately for human review) and the run continues.

**Output:** `FileRecord` (root, relative path, sha256, source_system, is_official).

### 2. Read headers (`ingest/header.py`, `reader/*`)

Each file is passed to the reader for its extension. A reader returns the header as raw text, `{label: value}`, or `None`. Values are **not** interpreted here.

| Format | Reader | Where the header is found |
|---|---|---|
| `.docx` | `docx_reader` | a table whose first column holds *Document ID* / *Memo ID*; otherwise the leading `Key: value` lines |
| `.pdf` | `pdf_reader` | first page: running header (`… · ID · Version N`, then `Owner: …`), date rows, or an *"Effective \<date\>"* sentence |
| `.html` | `html_reader` | `Key: value` lines in the content div; doc_id from the title line (`WI-036 — …`) when missing |
| `.md` | `md_reader` | `---` front matter |
| `.eml` | `eml_reader` | Date / From / To / Subject; doc_id from the `EML-nnn` filename |
| `.xlsx`, `.pptx` | none | no reader; the registry is used instead |

29 files have no header: 13 xlsx, 8 pptx, 7 scanned PDFs (no text layer), and 1 docx (LTR-04 v1).

### 3. Normalize (`ingest/normalize.py`)

Maps each raw header onto canonical fields:

| Field | Rule |
|---|---|
| `doc_id` | *Document ID*, else *Memo ID*, else the eCFR path (`regulations/reg-e/1005.11/…` → `REG-E-1005.11`) |
| `version` | `"2"` or `"2.0"` → 2; anything else (`"2.5"`, `"v2"`) → none |
| `valid_from` | the **effective** date, by label priority: effective / edition > issue > meeting date > plain *Date*. *Last updated* and *Status at issue* never count (Design rule 2). |
| `owner`, `title`, `replaces` | copied as text (title falls back to *Subject*) |

Dates are parsed from ISO, long form (*January 1, 2025*) and email format. Template text such as `{{Date}}` gives no date.

**Output:** `NormalizedRecord`.

### 4. Reconcile with the registry (`ingest/reconcile.py`)

The registry row for the same path is merged in. Every decision that is not a clean match is written to the **recon log**.

| Rule | Logged as |
|---|---|
| The header wins; the registry fills gaps | — |
| Header and registry both have a value and they differ | `disagree` (both values kept in the log) |
| Owner: only the name before the first comma is kept | `disagree` with the full header value, when it differs from the registry |
| No doc_id **and** no date → the file stays a file only, with no version | `file_only` (one entry, nothing else checked) |
| No effective date found anywhere | `missing` |
| No version → defaults to 1 (not for eCFR; numbered in step 5) | `default` |

If the registry lists the same path twice, the row with the higher version is used.

**Baseline result:** 53 log entries.

| Field | Reason | Count |
|---|---|---|
| title | disagree | 24 |
| version | default | 21 |
| record | file_only | 6 |
| valid_from | missing | 1 (IA-2025-02, scanned and blank in the registry) |
| owner | disagree | 1 |

### 5. Number regulation versions (`link.number_regulations`)

eCFR files carry no version number. For each regulation doc_id, its files are sorted by `valid_from` and numbered 1, 2, 3… (Design rule 12).

**Result:** 40 regulations, 132 versions.

### 6. Group into versions (`link.group_versions`)

Records are grouped by **(doc_id, version)** into one `VersionRecord` each.

- Records without a doc_id are left out; they remain files only.
- **Shared-drive files are left out**: they are unofficial copies, never the source of a version (Design rules 9 and 11).
- When a version has several official files, they are sorted by path. The first is the **content file** and supplies the metadata. The only case is JA-121 v1, which has two identical files.

**Result:** 486 versions (354 corpus + 132 regulation).

### 7. Set end dates (`link.add_valid_to`)

Within each doc_id, versions are sorted by **version number** (dates can be missing; version numbers can't). Each version's `valid_to` is the next version's `valid_from`. The latest version stays open (`valid_to` empty).

**Result:** 175 versions closed, 311 open.

### 8. Link superseded documents (`link.link_supersedes`)

In 2023 the DOP-2xx procedures were renumbered to CPS-SOP-2xx (Design rule 10). The first CPS-SOP version carries `Replaces: DOP-xxx` in its header.

- Only **version 1** of a CPS-SOP is linked. CPS-SOP-211 v2 and CPS-SOP-219 v2 also say *Replaces*, but they replace their own v1, so they are ignored.
- The new version gets `supersedes` = the **latest** version of the old document.
- That old version is closed: its `valid_to` becomes the new version's `valid_from`. Without this, the DOP would look in force today.

Example: CPS-SOP-201 v1 (2023-06-05) supersedes DOP-201 v2, so DOP-201 v2 is valid until 2023-06-05.

**Result:** 35 links. Versions closed rises to 210, and 276 stay open.

### 9. Load into SQLite (`store/db.py`, `store/load.py`)

`create_db()` opens the database, turns on foreign keys and applies `store/schema.sql`. `load()` writes everything and commits **once**, so a failure leaves nothing half-written.

Ids are UUIDs, generated up front for every file and version. Because `physical_file` and `versions` reference each other, the insert order is fixed:

| Order | Action | Rows |
|---|---|---|
| 1 | `document`: one row per doc_id, title from the latest version, type from the doc_id prefix | 311 |
| 2 | `physical_file`, with `version_id` empty | 496 |
| 3 | `versions`, with `supersedes_version_id` empty | 486 |
| 4 | fill `physical_file.version_id` | 487 linked, 9 file-only |
| 5 | fill `versions.supersedes_version_id` | 35 |
| 6 | `runs`: one `baseline` row | 1 |
| 7 | `recon_log`, every row tagged with the run id | 53 |

## Data model

```mermaid
erDiagram
    document ||--o{ versions : "has"
    versions ||--o{ physical_file : "stored in"
    versions |o--o| physical_file : "content file"
    versions |o--o| versions : "supersedes"
    runs ||--o{ recon_log : "records"
```

| Table | One row per | Key columns |
|---|---|---|
| `document` | document | `doc_id`, `title`, `type` |
| `versions` | version of a document | `doc_id`, `version`, `valid_from`, `valid_to`, `owner`, `content_file_id`, `supersedes_version_id` |
| `physical_file` | file on disk | `file_path`, `sha256`, `source_system`, `is_official`, `version_id` (empty = file only) |
| `runs` | ingest run | `kind` (`baseline` / `change_feed`), `started_at` |
| `recon_log` | reconcile decision | `field`, `header_value`, `registry_value`, `chosen`, `reason` |

**Document types** come from the doc_id prefix (for example `CPS-SOP` / `DOP` → procedure, `WI` / `JA` / `SCR` / `FAQ` → work_instruction). Baseline mix: procedure 70, work_instruction 61, memo 49, law 40, customer_facing 20, report 20, minutes 20, training 17, policy 14.

**Status is never stored.** Whether a version is active, superseded or not yet in force depends on the question's as-of date. It is computed at query time from `valid_from` and `valid_to` (Design rules 3 and 8).

## Baseline numbers at a glance

| | Count |
|---|---|
| Files ingested | 496 (364 corpus + 132 regulation) |
| Unofficial (shared drive) | 9 |
| Documents | 311 |
| Versions | 486 |
| Versions closed / open | 210 / 276 |
| Supersede links | 35 |
| Files with no version | 9 |
| Recon log entries | 53 |

## How to run

```python
from pathlib import Path
from policypilot.ingest.pipeline import run_baseline
from policypilot.store.db import create_db
from policypilot.store.load import load

conn = create_db(Path("out/policypilot.db"))
load(conn, *run_baseline())
```

Run this from the repository root, because the data paths are relative. The `out/` folder and `*.db` files are git-ignored. Tests: `uv run pytest`.

## Not covered yet / open points

- **Change feed (M5):** `changes/release-*` events (UPSERT / RETIRE / DELETE) are not applied yet. The schema already has `runs.kind = 'change_feed'` and `physical_file.deleted_on` for them.
- **Body text:** readers extract headers only. Full text extraction and chunking are part of M2.
- **xlsx / pptx:** no reader; these files rely on the registry.
- **Email officialness:** emails are treated as official for now (TODO in `walk.py`).
- **Re-runs:** `load()` assumes an empty database. Running it twice on the same file fails on the unique `file_path`.
