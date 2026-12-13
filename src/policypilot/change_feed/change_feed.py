import hashlib
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

from policypilot.ingest.header import attach_headers
from policypilot.ingest.normalize import normalize, parse_date
from policypilot.ingest.walk import classify
from policypilot.model import FileRecord, NormalizedRecord, VersionRecord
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
    release_dir: str, change_event: dict
) -> FileRecord | None:
    """Build the FileRecord for an event's new file, with its header read.

    root is the release's files/ folder and path is the event's target_path, so
    root / path is the new file while the DB stores target_path. Returns None
    when target_path is under an unknown folder (rule 7: quarantine).
    """
    file_path = Path(f"{CHANGES_DIR}/{release_dir}/{change_event['file']}")
    hash256 = hashlib.sha256(file_path.read_bytes()).hexdigest()
    classified = classify(Path(change_event["target_path"]))
    if classified is None:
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


def compare_header_event(
    normalize_record: NormalizedRecord, change_event: dict
) -> bool:
    """Compare the file header with the event for version, doc_id and title.

    The event's value is always the one used (rule 1); differences and fields
    missing from the header are only reported. Returns True (skip the event)
    when a field is missing from both the header and the event.
    """
    any_none_field = False
    for field in NONE_FIELD_CHECK:
        attr = getattr(normalize_record, field)
        if attr is None and change_event[field] is None:
            print(
                f"{field} in normalized version is none {change_event[field]} is also none. Returning from UPSERT function. tmp will replace with log"
            )
            any_none_field = True
            return any_none_field
        elif attr is None:
            print(
                f"{field} in normalized version is none {change_event[field]} will be used. tmp will replace with log"
            )
        elif attr != change_event[field]:
            print(
                f"After Normalize finding diff in {field} {attr} != {change_event[field]}. tmp will replace with log"
            )

    return any_none_field


def write_upsert_event(conn: sqlite3.Connection, release_dir: str, change_event: dict):
    """Apply one UPSERT: add the new version, its file and its chunks.

    Skipped (nothing written) for an unknown path, a sha mismatch, a field
    missing from both header and event, no usable date, or a version that is
    already in the DB (same sha: already applied; different sha: needs review,
    rule 5). valid_from is the event's effective_from, else the
    header's date. New doc_id -> document row first. Existing doc_id -> the
    live file at target_path gets deleted_on (option B), and the superseded
    version is closed (valid_to) and linked (supersedes_version_id).
    The caller commits.
    """
    feed_doc_id = change_event["doc_id"]
    matched_entry_in_document, matched_in_version, old_matched_in_version = look_up_db(
        conn, change_event
    )
    new_file_record: FileRecord | None = make_file_record_from_event(
        release_dir, change_event
    )
    if new_file_record is None:
        print(f"Unknown path {change_event['target_path']}. tmp will replace with log")
        return
    if new_file_record.sha256 != change_event["sha256"]:
        print(
            f"sha mismatch {new_file_record.sha256}!= {change_event['sha256']}. tmp will replace with log"
        )
        return
    event_parsed_date = parse_date(change_event["effective_from"])
    normalize_record: NormalizedRecord = normalize(new_file_record)
    if compare_header_event(normalize_record, change_event):
        return
    if event_parsed_date is None:
        if normalize_record.valid_from is None:
            print(
                "Need to review why valid_from is not present in event and records. tmp will replace with log"
            )
            return
        event_parsed_date = normalize_record.valid_from
        print(
            f" {change_event['effective_from']} did not  parse correctly falling back to  {normalize_record.valid_from}. tmp will replace with log"
        )
    elif normalize_record.valid_from != event_parsed_date:
        print(
            f"After Normalize finding diff in valid_from {normalize_record.valid_from} != {event_parsed_date}. tmp will replace with log"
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
    else:
        if matched_in_version:
            match_for_sha_value = conn.execute(
                "SELECT * FROM physical_file where version_id = ?",
                (matched_in_version["version_id"],),
            ).fetchone()
            if match_for_sha_value is None:
                print(
                    "SHA value not fond in DB. This needs review. tmp will replace with log"
                )
                return
            if match_for_sha_value["sha256"] != change_event["sha256"]:
                print(
                    f"sha mismatch in DB data {match_for_sha_value['sha256']}!= {change_event['sha256']}. This needs review. tmp will replace with log"
                )
                return
            print("Data already present . tmp will replace with log")
            return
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
        physical_file_load(conn, [new_file_record], file_ids)
        versions_load(conn, [new_version], version_ids, file_ids)
        update_version_in_physical(conn, [new_version], version_ids, file_ids)
        load_chunks(conn, [new_version], version_ids)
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


def write_retire_event(conn: sqlite3.Connection, change_event: dict):
    """Apply one RETIRE: valid_to of the event's version = effective_from.

    Chunks and files are kept for history; the as-of filter hides the version
    from that date. Overwrites an existing valid_to (the feed wins). Skipped
    when the version is unknown or effective_from is not after its valid_from.
    """
    _, matched_in_version, _ = look_up_db(conn, change_event)
    event_parsed_date = parse_date(change_event["effective_from"])
    if event_parsed_date is None:
        print(
            "Need to review why valid_from is not present in event and records in Retire event. tmp will replace with log"
        )
        return
    if matched_in_version is None:
        print(
            f"Nothing to retire in {change_event['target_path']}. tmp will replace with log"
        )
        return
    if matched_in_version["valid_to"] is not None:
        print(
            f"Logging the exiting valid to date {matched_in_version['valid_to']} that will be updated with {event_parsed_date.isoformat()}. tmp will replace with log"
        )
    if (
        matched_in_version["valid_from"] is not None
        and matched_in_version["valid_from"] < event_parsed_date.isoformat()
    ):
        conn.execute(
            "UPDATE versions SET valid_to = ? WHERE version_id = ?",
            (event_parsed_date.isoformat(), matched_in_version["version_id"]),
        )
    else:
        print(
            f"need review as {matched_in_version['valid_from']} in Null or later the new effective date"
        )


def write_delete_event(conn: sqlite3.Connection, change_event: dict):
    """Apply one DELETE: the live file at target_path gets deleted_on.

    Matched by path (the event has no doc_id); the row is kept for history
    and the chunks of its version are dropped (rule 5: metadata only).
    Files already replaced (deleted_on set) are left alone.
    """
    match_target_path = conn.execute(
        "SELECT * FROM physical_file where file_path = ? AND deleted_on IS NULL",
        (str(change_event["target_path"]),),
    ).fetchone()
    event_parsed_date = parse_date(change_event["effective_from"])
    if event_parsed_date is None:
        print(
            "Need to review why valid_from is not present in event and records in Delete event. tmp will replace with log"
        )
        return
    if match_target_path:
        conn.execute(
            "UPDATE physical_file set deleted_on = ? where file_path = ? AND deleted_on IS NULL",
            (
                event_parsed_date.isoformat(),
                str(change_event["target_path"]),
            ),
        )
        if match_target_path["version_id"] is not None:
            conn.execute(
                "DELETE FROM chunks WHERE version_id = ?",
                (match_target_path["version_id"],),
            )
    else:
        print(
            f"Nothing to delete in {change_event['target_path']}. tmp will replace with log"
        )


if __name__ == "__main__":
    events_by_release = read_event_jsonl()
    print([len(events) for events in events_by_release.values()])
    conn = sqlite3.connect(TMP_DB_PATH)
    conn.row_factory = sqlite3.Row
    for release, events in events_by_release.items():
        for event in events:
            if event.get("action") == "UPSERT":
                write_upsert_event(conn, release, event)
            elif event.get("action") == "RETIRE":
                write_retire_event(conn, event)
            elif event.get("action") == "DELETE":
                write_delete_event(conn, event)
    conn.commit()
    conn.close()
