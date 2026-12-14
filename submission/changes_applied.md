# Changes applied

Run 2 · 2026-12-13 · 7 events · 18 log rows (recon_log, step = change_feed)

Rule 1: the change feed wins over the file header; differences are logged.
Option B: a replaced file keeps its row with deleted_on set.

## release-01_2026-11-25

| Event | Action | Document | Effective | What the system did |
|---|---|---|---|---|
| evt_r1_001 | UPSERT | CPS-SOP-211 v3 | 2026-12-01 | replaced: old file kept for history (deleted_on): 2026-12-01; applied: new version: CPS-SOP-211 v3 from 2026-12-01; superseded: old version closed (valid_to): v2 to 2026-12-01 |
| evt_r1_002 | UPSERT | OB-2026-21 v1 | 2026-11-25 | missing in header (version): 1; change_feed wins (title): Ops Bulletin: auto-provisional credit threshold raised to $500 [was: Auto-provisional credit threshold raised to $500]; applied: new document: OB-2026-21 v1 from 2026-11-25 |

## release-02_2026-11-27

| Event | Action | Document | Effective | What the system did |
|---|---|---|---|---|
| evt_r2_003 | UPSERT | OB-2026-21 v2 | 2026-11-27 | change_feed wins (title): Ops Bulletin: auto-provisional credit threshold raised to $500 [was: Auto-provisional credit threshold raised to $500]; replaced: old file kept for history (deleted_on): 2026-11-27; applied: new version: OB-2026-21 v2 from 2026-11-27; superseded: old version closed (valid_to): v1 to 2026-11-27 |
| evt_r2_005 | UPSERT | MEMO-2026-11 v1 | 2026-11-27 | missing in header (version): 1; applied: new document: MEMO-2026-11 v1 from 2026-11-27 |
| evt_r2_090 | RETIRE | WI-031 v1 | 2026-11-27 | retired (valid_to): 2026-11-27 |
| evt_r2_091 | DELETE | Provisional Credit Procedure FINAL.docx | 2026-11-27 | deleted: file kept as metadata, 0 chunks dropped (deleted_on): 2026-11-27 |

## release-03_2026-11-28

| Event | Action | Document | Effective | What the system did |
|---|---|---|---|---|
| evt_r3_004 | UPSERT | OB-2026-21 v3 | 2026-11-28 | change_feed wins (title): Ops Bulletin: auto-provisional credit threshold raised to $500 [was: Auto-provisional credit threshold raised to $500]; replaced: old file kept for history (deleted_on): 2026-11-28; applied: new version: OB-2026-21 v3 from 2026-11-28; superseded: old version closed (valid_to): v2 to 2026-11-28 |
