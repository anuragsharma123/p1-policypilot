"""M5 change feed: apply the release events in changes/ to the DB.

UPSERT adds a version (file, chunks, closes the superseded version), RETIRE
closes a version, DELETE marks a file deleted. Every decision becomes a
recon_log row (step = change_feed) and a line in submission/changes_applied.md.
Rules: Design_Notes 1, 5 and 7.
"""

import hashlib
import json
import sqlite3
from datetime import date
from pathlib import Path
from uuid import uuid4

from policypilot.ingest.header import attach_headers
from policypilot.ingest.normalize import normalize, parse_date
from policypilot.ingest.walk import classify
from policypilot.model import FileRecord, NormalizedRecord, ReconEntry, VersionRecord
from policypilot.store.load import (
    document_load,
    load_chunks,
    physical_file_load,
    update_version_in_physical,
    versions_load,
)

CHANGES_DIR = Path("changes/")
DB_PATH = "out/policypilot.db"
TMP_DB_PATH = "out/test_m5.db"
CHANGES_APPLIED = Path("submission/changes_applied.md")
NONE_FIELD_CHECK = ["version", "doc_id", "title"]


def read_event_jsonl(root_path: Path = CHANGES_DIR) -> dict[str, list[dict]]:
    """Read every release's events.jsonl, keyed by release folder name.

    Releases are sorted by name (release-01, 02, 03), so they are applied in
    order; events keep their order within a release. Blank lines are skipped.
    """
    event_json_data: dict[str, list[dict]] = {}
    for events_file in sorted(root_path.glob("release-*/events.jsonl")):
        release = events_file.parent.name  # e.g. "release-01_2026-11-25"
        events = []
        with events_file.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    event = json.loads(line)
                    events.append(event)
        event_json_data[release] = events
    return event_json_data


def look_up_db(
    conn: sqlite3.Connection, change_event: dict
) -> tuple[sqlite3.Row | None, sqlite3.Row | None, sqlite3.Row | None]:
    """Return what the DB already holds for an event, as rows (None = not found).

    (document row of the event's doc_id,
     versions row of the event's own (doc_id, version) -> already applied,
     versions row of the version it supersedes -> to be closed).
    The third is None when the event has no supersedes (new doc, RETIRE, DELETE).
    """
    feed_doc_id = change_event["doc_id"]
    version_id = change_event["version"]
    matched_entry_in_document = conn.execute(
        "SELECT * FROM document where doc_id = ?", (feed_doc_id,)
    ).fetchone()
    matched_in_version = conn.execute(
        "SELECT * FROM versions where doc_id = ? and version = ?",
        (feed_doc_id, version_id),
    ).fetchone()
    supersedes = change_event.get("supersedes")
    old_matched_in_version = None
    if supersedes and supersedes["version"]:
        old_doc_id = supersedes["doc_id"]
        old_version_id = supersedes["version"]
        old_matched_in_version = conn.execute(
            "SELECT * FROM versions where doc_id = ? and version = ?",
            (old_doc_id, old_version_id),
        ).fetchone()
    return (matched_entry_in_document, matched_in_version, old_matched_in_version)


def make_file_record_from_event(
    release_dir: str, change_event: dict, entries: list[ReconEntry] | None = None
) -> FileRecord | None:
    """Build the FileRecord for an event's new file, with its header read.

    root is the release's files/ folder and path is the event's target_path, so
    root / path is the new file while the DB stores target_path. Returns None
    when target_path is under an unknown folder (rule 7: quarantine) or the release file is missing.
    """
    if entries is None:
        entries: list[ReconEntry] = []
    file_path = Path(f"{CHANGES_DIR}/{release_dir}/{change_event['file']}")
    if not file_path.exists():
        entries.append(
            log_entry(
                change_event,
                "file",
                "skipped: file missing from release",
                None,
                f"skipped: {CHANGES_DIR}/{release_dir}/{change_event['file']}",
            )
        )
        return None
    hash256 = hashlib.sha256(file_path.read_bytes()).hexdigest()
    classified = classify(Path(change_event["target_path"]))
    if classified is None:
        entries.append(
            log_entry(
                change_event,
                "file",
                "skipped: unknown path, quarantined",
                None,
                f"{change_event['target_path']}",
            )
        )
        return None
    source_name, official = classified
    newfile = FileRecord(
        root=Path(f"{CHANGES_DIR}/{release_dir}/files"),
        path=Path(change_event["target_path"]),
        sha256=hash256,
        source_system=source_name,
        is_official=official,
    )
    attach_headers([newfile])
    return newfile


def log_entry(
    change_event: dict,
    field: str,
    reason: str,
    header_value: object = None,
    chosen: object = None,
) -> ReconEntry:
    """One recon_log row for a change event (registry_value is unused in M5)."""
    return ReconEntry(
        path=Path(change_event.get("target_path", "")),
        field=field,
        header_value=None if header_value is None else str(header_value),
        registry_value=None,
        chosen=None if chosen is None else str(chosen),
        reason=reason,
        event_id=change_event.get("event_id"),
    )


def compare_header_event(
    normalize_record: NormalizedRecord,
    change_event: dict,
    entries: list[ReconEntry] | None = None,
) -> bool:
    """Compare the file header with the event for version, doc_id and title.

    The event's value is always the one used (rule 1); differences and fields
    missing from the header are added to entries. Returns True (skip the event)
    when a field is missing from both the header and the event.
    """
    if entries is None:
        entries = []
    any_none_field = False
    for field in NONE_FIELD_CHECK:
        attr = getattr(normalize_record, field)
        if attr is None and change_event[field] is None:
            entries.append(
                log_entry(
                    change_event, field, "needs review: missing in header and event"
                )
            )
            any_none_field = True
            return any_none_field
        elif attr is None:
            entries.append(
                log_entry(
                    change_event, field, "missing in header", None, change_event[field]
                )
            )
        elif attr != change_event[field]:
            entries.append(
                log_entry(
                    change_event, field, "change_feed wins", attr, change_event[field]
                )
            )

    return any_none_field


def write_upsert_event(
    conn: sqlite3.Connection, release_dir: str, change_event: dict
) -> list[ReconEntry]:
    """Apply one UPSERT: add the new version, its file and its chunks.

    Skipped (nothing written) for an unknown path, a sha mismatch, a field
    missing from both header and event, no usable date, or a version that is
    already in the DB (same sha: already applied; different sha: needs review,
    rule 5). valid_from is the event's effective_from, else the
    header's date. New doc_id -> document row first. Existing doc_id -> the
    live file at target_path gets deleted_on (option B), and the superseded
    version is closed (valid_to) and linked (supersedes_version_id).
    Returns the recon_log entries for this event. The caller commits.
    """
    entries: list[ReconEntry] = []
    feed_doc_id = change_event["doc_id"]
    matched_entry_in_document, matched_in_version, old_matched_in_version = look_up_db(
        conn, change_event
    )
    new_file_record: FileRecord | None = make_file_record_from_event(
        release_dir, change_event, entries
    )
    if new_file_record is None:
        return entries
    if new_file_record.sha256 != change_event["sha256"]:
        entries.append(
            log_entry(
                change_event,
                "sha256",
                "skipped: sha mismatch with event",
                new_file_record.sha256,
                change_event["sha256"],
            )
        )
        return entries
    event_parsed_date = parse_date(change_event["effective_from"])
    normalize_record: NormalizedRecord = normalize(new_file_record)
    if compare_header_event(normalize_record, change_event, entries):
        return entries
    if event_parsed_date is None:
        if normalize_record.valid_from is None:
            entries.append(
                log_entry(
                    change_event,
                    "valid_from",
                    "needs review: no date in event or header",
                )
            )
            return entries
        event_parsed_date = normalize_record.valid_from
        entries.append(
            log_entry(
                change_event,
                "valid_from",
                "event date unparseable, header used",
                normalize_record.valid_from,
                normalize_record.valid_from,
            )
        )
    elif normalize_record.valid_from != event_parsed_date:
        entries.append(
            log_entry(
                change_event,
                "valid_from",
                "change_feed wins",
                normalize_record.valid_from,
                event_parsed_date,
            )
        )
    new_version = VersionRecord(
        doc_id=feed_doc_id,
        version=change_event.get("version"),
        valid_from=event_parsed_date,
        owner=change_event.get("owner"),
        title=change_event.get("title"),
        replaces=None,
        files=[new_file_record],
        content_file=new_file_record,
    )

    file_ids = {}
    version_ids = {}
    file_ids[str(new_file_record.path)] = str(uuid4())
    version_ids[(new_version.doc_id, new_version.version)] = str(uuid4())
    if not matched_entry_in_document:
        document_load(conn, [new_version])
        physical_file_load(conn, [new_file_record], file_ids)
        versions_load(conn, [new_version], version_ids, file_ids)
        update_version_in_physical(conn, [new_version], version_ids, file_ids)
        load_chunks(conn, [new_version], version_ids)
        entries.append(
            log_entry(
                change_event,
                "version",
                "applied: new document",
                chosen=f"{feed_doc_id} v{new_version.version} from {event_parsed_date}",
            )
        )
    else:
        if matched_in_version:
            match_for_sha_value = conn.execute(
                "SELECT * FROM physical_file where version_id = ?",
                (matched_in_version["version_id"],),
            ).fetchone()
            if match_for_sha_value is None:
                entries.append(
                    log_entry(
                        change_event, "file", "needs review: version has no file row"
                    )
                )
                return entries
            if match_for_sha_value["sha256"] != change_event["sha256"]:
                entries.append(
                    log_entry(
                        change_event,
                        "sha256",
                        "needs review: same version, different file",
                        match_for_sha_value["sha256"],
                        change_event["sha256"],
                    )
                )
                return entries
            entries.append(
                log_entry(change_event, "version", "skipped: already applied")
            )
            return entries
        match_target_path = conn.execute(
            "SELECT * FROM physical_file where file_path = ? AND deleted_on IS NULL",
            (str(new_file_record.path),),
        ).fetchone()
        if match_target_path:
            conn.execute(
                "UPDATE physical_file set deleted_on = ? where file_path = ?  AND deleted_on IS NULL",
                (
                    event_parsed_date.isoformat(),
                    str(new_file_record.path),
                ),
            )
            entries.append(
                log_entry(
                    change_event,
                    "deleted_on",
                    "replaced: old file kept for history",
                    chosen=event_parsed_date.isoformat(),
                )
            )
        physical_file_load(conn, [new_file_record], file_ids)
        versions_load(conn, [new_version], version_ids, file_ids)
        update_version_in_physical(conn, [new_version], version_ids, file_ids)
        load_chunks(conn, [new_version], version_ids)
        entries.append(
            log_entry(
                change_event,
                "version",
                "applied: new version",
                chosen=f"{feed_doc_id} v{new_version.version} from {event_parsed_date}",
            )
        )
        if old_matched_in_version is not None:
            conn.execute(
                "UPDATE versions SET valid_to = ? WHERE version_id = ?",
                (event_parsed_date.isoformat(), old_matched_in_version["version_id"]),
            )
            conn.execute(
                "UPDATE versions SET supersedes_version_id = ? WHERE version_id = ?",
                (
                    old_matched_in_version["version_id"],
                    version_ids[(new_version.doc_id, new_version.version)],
                ),
            )
            entries.append(
                log_entry(
                    change_event,
                    "valid_to",
                    "superseded: old version closed",
                    old_matched_in_version["valid_to"],
                    f"v{old_matched_in_version['version']} to {event_parsed_date}",
                )
            )
    return entries


def write_retire_event(
    conn: sqlite3.Connection, change_event: dict
) -> list[ReconEntry]:
    """Apply one RETIRE: valid_to of the event's version = effective_from.

    Chunks and files are kept for history; the as-of filter hides the version
    from that date. Overwrites an existing valid_to (the feed wins). Skipped
    when the version is unknown or effective_from is not after its valid_from.
    Returns the recon_log entries for this event.
    """
    entries: list[ReconEntry] = []
    _, matched_in_version, _ = look_up_db(conn, change_event)
    event_parsed_date = parse_date(change_event["effective_from"])
    if event_parsed_date is None:
        entries.append(
            log_entry(
                change_event,
                "valid_to",
                "needs review: event date unparseable",
                chosen=change_event["effective_from"],
            )
        )
        return entries
    if matched_in_version is None:
        entries.append(log_entry(change_event, "version", "skipped: nothing to retire"))
        return entries
    if (
        matched_in_version["valid_from"] is not None
        and matched_in_version["valid_from"] < event_parsed_date.isoformat()
    ):
        conn.execute(
            "UPDATE versions SET valid_to = ? WHERE version_id = ?",
            (event_parsed_date.isoformat(), matched_in_version["version_id"]),
        )
        entries.append(
            log_entry(
                change_event,
                "valid_to",
                "retired",
                matched_in_version["valid_to"],
                event_parsed_date.isoformat(),
            )
        )
    else:
        entries.append(
            log_entry(
                change_event,
                "valid_to",
                "needs review: retire date not after valid_from",
                matched_in_version["valid_from"],
                event_parsed_date.isoformat(),
            )
        )
    return entries


def write_delete_event(
    conn: sqlite3.Connection, change_event: dict
) -> list[ReconEntry]:
    """Apply one DELETE: the live file at target_path gets deleted_on.

    Matched by path (the event has no doc_id); the row is kept for history
    and the chunks of its version are dropped (rule 5: metadata only).
    Files already replaced (deleted_on set) are left alone.
    Returns the recon_log entries for this event.
    """
    entries: list[ReconEntry] = []
    match_target_path = conn.execute(
        "SELECT * FROM physical_file where file_path = ? AND deleted_on IS NULL",
        (str(change_event["target_path"]),),
    ).fetchone()
    event_parsed_date = parse_date(change_event["effective_from"])
    if event_parsed_date is None:
        entries.append(
            log_entry(
                change_event,
                "deleted_on",
                "needs review: event date unparseable",
                chosen=change_event["effective_from"],
            )
        )
        return entries
    if match_target_path:
        conn.execute(
            "UPDATE physical_file set deleted_on = ? where file_path = ? AND deleted_on IS NULL",
            (
                event_parsed_date.isoformat(),
                str(change_event["target_path"]),
            ),
        )
        dropped = 0
        if match_target_path["version_id"] is not None:
            dropped = conn.execute(
                "DELETE FROM chunks WHERE version_id = ?",
                (match_target_path["version_id"],),
            ).rowcount
        entries.append(
            log_entry(
                change_event,
                "deleted_on",
                f"deleted: file kept as metadata, {dropped} chunks dropped",
                chosen=event_parsed_date.isoformat(),
            )
        )
    else:
        entries.append(log_entry(change_event, "file", "skipped: nothing to delete"))
    return entries


def save_log(conn: sqlite3.Connection, entries: list[ReconEntry]) -> int:
    """Insert one change_feed run and all its recon_log rows; return the run_id."""
    run_id = conn.execute(
        "INSERT INTO runs (started_at, kind) VALUES (?, ?)",
        (date.today().isoformat(), "change_feed"),
    ).lastrowid
    conn.executemany(
        "INSERT INTO recon_log (run_id, step, path, field, header_value,"
        " registry_value, chosen, reason, event_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                run_id,
                "change_feed",
                str(e.path),
                e.field,
                e.header_value,
                e.registry_value,
                e.chosen,
                e.reason,
                e.event_id,
            )
            for e in entries
        ],
    )
    return run_id


def _describe(entry: ReconEntry) -> str:
    """One entry as text, e.g. 'change_feed wins (title): Ops Bulletin: ...'."""
    text = entry.reason
    if entry.field and not entry.reason.startswith(("applied", "skipped: already")):
        text += f" ({entry.field})"
    if entry.chosen:
        text += f": {entry.chosen}"
    if entry.header_value is not None:
        text += f" [was: {entry.header_value}]"
    return text


def write_changes_applied(
    events_by_release: dict[str, list[dict]],
    entries: list[ReconEntry],
    run_id: int,
    out_path: Path = CHANGES_APPLIED,
) -> None:
    """Write submission/changes_applied.md: what was done for each event, per release.

    One table per release (in order), one row per event; the last column joins
    that event's recon_log entries (reason, field, value used, old value).
    """
    by_event: dict[str | None, list[ReconEntry]] = {}
    for entry in entries:
        by_event.setdefault(entry.event_id, []).append(entry)

    n_events = sum(len(events) for events in events_by_release.values())
    lines = [
        "# Changes applied",
        "",
        (
            f"Run {run_id} · {date.today().isoformat()} · {n_events} events · "
            f"{len(entries)} log rows (recon_log, step = change_feed)"
        ),
        "",
        "Rule 1: the change feed wins over the file header; differences are logged.",
        "Option B: a replaced file keeps its row with deleted_on set.",
    ]
    for release, events in events_by_release.items():
        lines += [
            "",
            f"## {release}",
            "",
            "| Event | Action | Document | Effective | What the system did |",
            "|---|---|---|---|---|",
        ]
        for event in events:
            if event.get("doc_id"):
                document = f"{event['doc_id']} v{event.get('version')}"
            else:
                document = Path(event.get("target_path", "")).name
            done = "; ".join(
                _describe(e) for e in by_event.get(event.get("event_id"), [])
            )
            cells = [
                event.get("event_id", ""),
                event.get("action", ""),
                document,
                event.get("effective_from", ""),
                done or "nothing logged",
            ]
            lines.append(
                "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_change_feed(
    conn: sqlite3.Connection, changes_dir: Path = CHANGES_DIR
) -> tuple[dict[str, list[dict]], list[ReconEntry], int]:
    """Apply every release in order, log it as one change_feed run, and commit.

    Returns (events by release, recon_log entries, run_id); the caller writes
    changes_applied.md. Unknown actions are logged and skipped.
    """
    conn.row_factory = sqlite3.Row
    events_by_release = read_event_jsonl(changes_dir)
    all_entries: list[ReconEntry] = []
    for release, events in events_by_release.items():
        for event in events:
            if event.get("action") == "UPSERT":
                all_entries.extend(write_upsert_event(conn, release, event))
            elif event.get("action") == "RETIRE":
                all_entries.extend(write_retire_event(conn, event))
            elif event.get("action") == "DELETE":
                all_entries.extend(write_delete_event(conn, event))
            else:
                all_entries.append(
                    log_entry(
                        event,
                        "action",
                        "skipped: unknown action",
                    )
                )
    run_id = save_log(conn, all_entries)
    conn.commit()
    return events_by_release, all_entries, run_id


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    events_by_release, all_entries, run_id = apply_change_feed(conn)
    conn.close()
    write_changes_applied(events_by_release, all_entries, run_id)
    print(f"run {run_id}: {len(all_entries)} log rows")
    for e in all_entries:
        print(e.event_id, e.field, e.reason, e.chosen or "")
