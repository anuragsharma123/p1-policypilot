import json
import sqlite3

import pytest

from policypilot.change_feed.change_feed import (
    compare_header_event,
    log_entry,
    look_up_db,
    make_file_record_from_event,
    read_event_jsonl,
    save_log,
    write_changes_applied,
    write_delete_event,
    write_retire_event,
    write_upsert_event,
)
from policypilot.model import FileRecord, NormalizedRecord
from policypilot.store.db import create_db

R1, R2, R3 = (
    "release-01_2026-11-25",
    "release-02_2026-11-27",
    "release-03_2026-11-28",
)
SOP_PATH = (
    "sharepoint/Disputes Ops Library/Procedures/CPS-SOP-211 Provisional Credit.docx"
)
OB_PATH = (
    "sharepoint/Disputes Ops Library/Memos and Bulletins/2026/"
    "OB-2026-21 Ops Bulletin- auto-provisional credit threshold raised to $500.docx"
)
FINAL_PATH = (
    "shared-drive/S_CPS_Disputes/Legacy/Provisional Credit Procedure FINAL.docx"
)


def fake_embed_chunks(texts: list[str]) -> list[bytes]:
    """Stand-in for the real model: one 1,536-byte BLOB per text."""
    return [bytes(1536) for _ in texts]


@pytest.fixture(scope="module")
def events() -> dict[str, list[dict]]:
    """The real release events, by release, from changes/."""
    return read_event_jsonl()


def _event(events, release: str, event_id: str) -> dict:
    return next(e for e in events[release] if e["event_id"] == event_id)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """A small DB as M1 left it: CPS-SOP-211 v2 live at its path, WI-031 v1
    open, and the unofficial FINAL.docx copy with no version."""
    monkeypatch.setattr("policypilot.store.load.embed_chunks", fake_embed_chunks)
    conn = create_db(tmp_path / "small.db")
    conn.row_factory = sqlite3.Row
    conn.executemany(
        "INSERT INTO document VALUES (?, ?, ?)",
        [
            ("CPS-SOP-211", "Provisional Credit", "procedure"),
            ("WI-031", "Referring to Fraud Operations", "work_instruction"),
        ],
    )
    conn.executemany(
        "INSERT INTO physical_file (file_id, file_path, sha256, source_system,"
        " is_official) VALUES (?, ?, 'old', ?, ?)",
        [
            ("f-sop", SOP_PATH, "Disputes Ops Library", True),
            (
                "f-wi",
                "wiki/OpsWiki/referring-to-fraud-operations.html",
                "OpsWiki",
                True,
            ),
            ("f-final", FINAL_PATH, "Shared drive", False),
        ],
    )
    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from, valid_to,"
        " content_file_id) VALUES (?, ?, ?, ?, NULL, ?)",
        [
            ("v-sop2", "CPS-SOP-211", 2, "2025-01-15", "f-sop"),
            ("v-wi1", "WI-031", 1, "2020-05-01", "f-wi"),
        ],
    )
    conn.execute(
        "UPDATE physical_file SET version_id = 'v-sop2' WHERE file_id = 'f-sop'"
    )
    conn.execute("UPDATE physical_file SET version_id = 'v-wi1' WHERE file_id = 'f-wi'")
    conn.commit()
    yield conn
    conn.close()


def _version(conn, doc_id: str, version: int):
    return conn.execute(
        "SELECT * FROM versions WHERE doc_id = ? AND version = ?", (doc_id, version)
    ).fetchone()


def _files_at(conn, path: str) -> list[tuple]:
    rows = conn.execute(
        "SELECT deleted_on, version_id FROM physical_file WHERE file_path = ?"
        " ORDER BY deleted_on IS NULL, deleted_on",
        (path,),
    ).fetchall()
    return [tuple(r) for r in rows]


def _count(conn, sql: str, params=()) -> int:
    return conn.execute(sql, params).fetchone()[0]


# --- read_event_jsonl ---


def test_reads_all_releases_in_order(events):
    assert list(events) == [R1, R2, R3]
    assert [len(evs) for evs in events.values()] == [2, 4, 1]


def test_reads_events_in_file_order(events):
    assert [e["event_id"] for e in events[R2]] == [
        "evt_r2_003",
        "evt_r2_005",
        "evt_r2_090",
        "evt_r2_091",
    ]


def test_release_folders_sorted_and_blank_lines_skipped(tmp_path):
    for name, ids in [("release-02_b", ["b1"]), ("release-01_a", ["a1", "a2"])]:
        (tmp_path / name).mkdir()
        lines = [json.dumps({"event_id": i}) for i in ids]
        (tmp_path / name / "events.jsonl").write_text("\n\n".join(lines) + "\n\n")
    result = read_event_jsonl(tmp_path)
    assert list(result) == ["release-01_a", "release-02_b"]
    assert [e["event_id"] for e in result["release-01_a"]] == ["a1", "a2"]


# --- look_up_db ---


def test_look_up_new_version_of_existing_doc(conn, events):
    doc, own, old = look_up_db(conn, _event(events, R1, "evt_r1_001"))
    assert doc["doc_id"] == "CPS-SOP-211"
    assert own is None  # v3 not applied yet
    assert old["version_id"] == "v-sop2"


def test_look_up_new_doc_finds_nothing(conn, events):
    assert look_up_db(conn, _event(events, R1, "evt_r1_002")) == (None, None, None)


def test_look_up_retire_has_no_supersedes_key(conn, events):
    _, own, old = look_up_db(conn, _event(events, R2, "evt_r2_090"))
    assert own["version_id"] == "v-wi1"
    assert old is None


def test_look_up_delete_with_null_doc_id(conn, events):
    assert look_up_db(conn, _event(events, R2, "evt_r2_091")) == (None, None, None)


# --- make_file_record_from_event ---


def test_file_record_reads_the_release_file_and_stores_target_path(events):
    event = _event(events, R1, "evt_r1_001")
    record = make_file_record_from_event(R1, event)
    assert str(record.path) == event["target_path"]
    assert (record.root / record.path).exists()
    assert str(record.root).endswith(f"{R1}/files")
    assert record.sha256 == event["sha256"]
    assert record.source_system == "Disputes Ops Library"
    assert record.is_official is True
    assert record.header is not None


def test_every_file_event_matches_its_sha(events):
    for release, evs in events.items():
        for event in evs:
            if event.get("file"):
                record = make_file_record_from_event(release, event)
                assert record.sha256 == event["sha256"], event["event_id"]


def test_unknown_target_folder_gives_none(events):
    event = dict(_event(events, R1, "evt_r1_001"), target_path="teams/x/new.docx")
    assert make_file_record_from_event(R1, event) is None


# --- compare_header_event ---


def _header(**fields) -> NormalizedRecord:
    values = {"doc_id": None, "version": None, "title": None} | fields
    file = FileRecord(
        root=None, path=None, sha256="", source_system="", is_official=True
    )
    return NormalizedRecord(
        file=file, valid_from=None, owner=None, replaces=None, **values
    )


EVENT_FIELDS = {"doc_id": "OB-2026-21", "version": 1, "title": "Ops Bulletin"}
EVENT = EVENT_FIELDS | {"event_id": "evt_x", "target_path": "sharepoint/x.docx"}


def _reasons(entries) -> list[tuple[str, str]]:
    return [(e.field, e.reason) for e in entries]


def test_compare_same_values_logs_nothing():
    entries = []
    assert compare_header_event(_header(**EVENT_FIELDS), EVENT, entries) is False
    assert entries == []


def test_compare_missing_in_header_is_logged_not_skipped():
    entries = []
    header = _header(doc_id="OB-2026-21", title="Ops Bulletin")  # no version
    assert compare_header_event(header, EVENT, entries) is False
    assert _reasons(entries) == [("version", "missing in header")]
    assert (entries[0].chosen, entries[0].event_id) == ("1", "evt_x")


def test_compare_different_values_logs_change_feed_wins():
    entries = []
    header = _header(**(EVENT_FIELDS | {"title": "Other title"}))
    assert compare_header_event(header, EVENT, entries) is False
    assert _reasons(entries) == [("title", "change_feed wins")]
    assert (entries[0].header_value, entries[0].chosen) == (
        "Other title",
        "Ops Bulletin",
    )


def test_compare_missing_in_both_skips():
    event = EVENT | {"version": None}
    assert compare_header_event(_header(doc_id="OB-2026-21", title="t"), event) is True


# --- write_upsert_event ---


def test_upsert_new_doc_adds_document_version_file_and_chunks(conn, events):
    write_upsert_event(conn, R1, _event(events, R1, "evt_r1_002"))
    assert (
        _count(conn, "SELECT COUNT(*) FROM document WHERE doc_id = 'OB-2026-21'") == 1
    )
    v1 = _version(conn, "OB-2026-21", 1)
    assert (v1["valid_from"], v1["valid_to"]) == ("2026-11-25", None)
    assert v1["supersedes_version_id"] is None
    assert _files_at(conn, OB_PATH) == [(None, v1["version_id"])]
    chunks = "SELECT COUNT(*) FROM chunks WHERE version_id = ?"
    assert _count(conn, chunks, (v1["version_id"],)) > 0


def test_upsert_new_version_closes_old_and_replaces_its_file(conn, events):
    write_upsert_event(conn, R1, _event(events, R1, "evt_r1_001"))
    v2, v3 = _version(conn, "CPS-SOP-211", 2), _version(conn, "CPS-SOP-211", 3)
    assert v2["valid_to"] == "2026-12-01"
    assert (v3["valid_from"], v3["valid_to"]) == ("2026-12-01", None)
    assert v3["supersedes_version_id"] == "v-sop2"
    # option B: old row kept with deleted_on, new row live
    assert _files_at(conn, SOP_PATH) == [
        ("2026-12-01", "v-sop2"),
        (None, v3["version_id"]),
    ]


def test_upsert_keeps_the_old_versions_chunks(conn, events):
    conn.execute(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES ('v-sop2', 0, 'h', 't')"
    )
    write_upsert_event(conn, R1, _event(events, R1, "evt_r1_001"))
    assert _count(conn, "SELECT COUNT(*) FROM chunks WHERE version_id = 'v-sop2'") == 1


def test_upsert_chain_of_three_versions(conn, events):
    write_upsert_event(conn, R1, _event(events, R1, "evt_r1_002"))
    write_upsert_event(conn, R2, _event(events, R2, "evt_r2_003"))
    write_upsert_event(conn, R3, _event(events, R3, "evt_r3_004"))
    windows = [
        (v["valid_from"], v["valid_to"])
        for v in (_version(conn, "OB-2026-21", n) for n in (1, 2, 3))
    ]
    assert windows == [
        ("2026-11-25", "2026-11-27"),
        ("2026-11-27", "2026-11-28"),
        ("2026-11-28", None),
    ]
    deleted = [d for d, _ in _files_at(conn, OB_PATH)]
    assert deleted == ["2026-11-27", "2026-11-28", None]


def test_upsert_applied_twice_adds_nothing_the_second_time(conn, events):
    event = _event(events, R1, "evt_r1_001")
    write_upsert_event(conn, R1, event)
    before = _count(conn, "SELECT COUNT(*) FROM physical_file")
    write_upsert_event(conn, R1, event)
    assert _count(conn, "SELECT COUNT(*) FROM physical_file") == before
    assert (
        _count(conn, "SELECT COUNT(*) FROM versions WHERE doc_id = 'CPS-SOP-211'") == 2
    )
    assert len([d for d, _ in _files_at(conn, SOP_PATH) if d is None]) == 1


def test_upsert_with_sha_mismatch_writes_nothing(conn, events):
    event = dict(_event(events, R1, "evt_r1_002"), sha256="bad")
    write_upsert_event(conn, R1, event)
    assert (
        _count(conn, "SELECT COUNT(*) FROM versions WHERE doc_id = 'OB-2026-21'") == 0
    )
    assert _files_at(conn, OB_PATH) == []


def test_upsert_with_unknown_path_writes_nothing(conn, events):
    event = dict(_event(events, R1, "evt_r1_002"), target_path="teams/x/new.docx")
    write_upsert_event(conn, R1, event)
    assert (
        _count(conn, "SELECT COUNT(*) FROM document WHERE doc_id = 'OB-2026-21'") == 0
    )


def test_upsert_unparseable_date_falls_back_to_header(conn, events):
    event = dict(_event(events, R1, "evt_r1_002"), effective_from="TBD")
    write_upsert_event(conn, R1, event)
    assert _version(conn, "OB-2026-21", 1)["valid_from"] == "2026-11-25"


# --- write_retire_event ---


def test_retire_closes_the_version(conn, events):
    write_retire_event(conn, _event(events, R2, "evt_r2_090"))
    assert _version(conn, "WI-031", 1)["valid_to"] == "2026-11-27"


def test_retire_keeps_the_file_live(conn, events):
    write_retire_event(conn, _event(events, R2, "evt_r2_090"))
    deleted = "SELECT COUNT(*) FROM physical_file WHERE file_id = 'f-wi' AND deleted_on IS NULL"
    assert _count(conn, deleted) == 1


def test_retire_overwrites_an_existing_valid_to(conn, events):
    conn.execute(
        "UPDATE versions SET valid_to = '2027-01-15' WHERE version_id = 'v-wi1'"
    )
    write_retire_event(conn, _event(events, R2, "evt_r2_090"))
    assert _version(conn, "WI-031", 1)["valid_to"] == "2026-11-27"


def test_retire_before_valid_from_is_skipped(conn, events):
    event = dict(_event(events, R2, "evt_r2_090"), effective_from="2019-01-01")
    write_retire_event(conn, event)
    assert _version(conn, "WI-031", 1)["valid_to"] is None


def test_retire_unknown_version_changes_nothing(conn, events):
    event = dict(_event(events, R2, "evt_r2_090"), version=9)
    write_retire_event(conn, event)
    assert _version(conn, "WI-031", 1)["valid_to"] is None


# --- write_delete_event ---


def test_delete_marks_the_live_file(conn, events):
    write_delete_event(conn, _event(events, R2, "evt_r2_091"))
    assert _files_at(conn, FINAL_PATH) == [("2026-11-27", None)]


def test_delete_leaves_replaced_rows_alone(conn, events):
    write_upsert_event(
        conn, R1, _event(events, R1, "evt_r1_001")
    )  # SOP v2 file replaced
    event = dict(_event(events, R2, "evt_r2_091"), target_path=SOP_PATH)
    write_delete_event(conn, event)
    assert [d for d, _ in _files_at(conn, SOP_PATH)] == ["2026-11-27", "2026-12-01"]


def test_delete_unknown_path_changes_nothing(conn, events):
    event = dict(_event(events, R2, "evt_r2_091"), target_path="shared-drive/none.docx")
    write_delete_event(conn, event)
    assert (
        _count(conn, "SELECT COUNT(*) FROM physical_file WHERE deleted_on IS NOT NULL")
        == 0
    )


def test_upsert_same_version_with_a_changed_file_needs_review(conn, events):
    event = _event(events, R1, "evt_r1_001")
    write_upsert_event(conn, R1, event)
    v3 = _version(conn, "CPS-SOP-211", 3)["version_id"]
    # someone edits v3's stored file in place: same version, different content
    conn.execute(
        "UPDATE physical_file SET sha256 = 'edited' WHERE version_id = ?", (v3,)
    )
    entries = write_upsert_event(conn, R1, event)
    assert _reasons(entries)[-1] == (
        "sha256",
        "needs review: same version, different file",
    )
    assert (
        _count(conn, "SELECT COUNT(*) FROM versions WHERE doc_id = 'CPS-SOP-211'") == 2
    )


def test_delete_drops_the_versions_chunks_and_keeps_the_file_row(conn, events):
    conn.execute(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES ('v-sop2', 0, 'h', 't')"
    )
    event = dict(_event(events, R2, "evt_r2_091"), target_path=SOP_PATH)
    write_delete_event(conn, event)
    assert _count(conn, "SELECT COUNT(*) FROM chunks WHERE version_id = 'v-sop2'") == 0
    assert _files_at(conn, SOP_PATH) == [("2026-11-27", "v-sop2")]


def test_retire_long_date_is_stored_as_iso(conn, events):
    event = dict(_event(events, R2, "evt_r2_090"), effective_from="November 27, 2026")
    write_retire_event(conn, event)
    assert _version(conn, "WI-031", 1)["valid_to"] == "2026-11-27"


def test_retire_unparseable_date_changes_nothing(conn, events):
    event = dict(_event(events, R2, "evt_r2_090"), effective_from="TBD")
    write_retire_event(conn, event)
    assert _version(conn, "WI-031", 1)["valid_to"] is None


def test_upsert_same_version_without_a_file_row_needs_review(conn, events):
    event = _event(events, R1, "evt_r1_001")
    write_upsert_event(conn, R1, event)
    v3 = _version(conn, "CPS-SOP-211", 3)["version_id"]
    conn.execute(
        "UPDATE versions SET content_file_id = NULL WHERE version_id = ?", (v3,)
    )
    conn.execute("DELETE FROM physical_file WHERE version_id = ?", (v3,))
    entries = write_upsert_event(conn, R1, event)
    assert _reasons(entries)[-1] == ("file", "needs review: version has no file row")


def test_upsert_same_version_same_file_is_already_applied(conn, events):
    event = _event(events, R1, "evt_r1_001")
    write_upsert_event(conn, R1, event)
    entries = write_upsert_event(conn, R1, event)
    assert _reasons(entries) == [("version", "skipped: already applied")]


# --- logging: entries and save_log ---


def test_upsert_new_version_logs_replace_apply_and_close(conn, events):
    entries = write_upsert_event(conn, R1, _event(events, R1, "evt_r1_001"))
    assert [r for _, r in _reasons(entries)] == [
        "replaced: old file kept for history",
        "applied: new version",
        "superseded: old version closed",
    ]
    assert {e.event_id for e in entries} == {"evt_r1_001"}
    assert {str(e.path) for e in entries} == {SOP_PATH}


def test_skipped_events_still_log_a_reason(conn, events):
    bad_sha = dict(_event(events, R1, "evt_r1_002"), sha256="bad")
    assert _reasons(write_upsert_event(conn, R1, bad_sha)) == [
        ("sha256", "skipped: sha mismatch with event")
    ]
    unknown = dict(_event(events, R2, "evt_r2_091"), target_path="shared-drive/x.docx")
    assert _reasons(write_delete_event(conn, unknown)) == [
        ("file", "skipped: nothing to delete")
    ]


def test_retire_logs_old_and_new_valid_to(conn, events):
    conn.execute(
        "UPDATE versions SET valid_to = '2027-01-15' WHERE version_id = 'v-wi1'"
    )
    (entry,) = write_retire_event(conn, _event(events, R2, "evt_r2_090"))
    assert (entry.reason, entry.header_value, entry.chosen) == (
        "retired",
        "2027-01-15",
        "2026-11-27",
    )


def test_delete_logs_how_many_chunks_were_dropped(conn, events):
    conn.execute(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES ('v-sop2', 0, 'h', 't')"
    )
    event = dict(_event(events, R2, "evt_r2_091"), target_path=SOP_PATH)
    (entry,) = write_delete_event(conn, event)
    assert entry.reason == "deleted: file kept as metadata, 1 chunks dropped"


def test_save_log_writes_one_run_and_every_entry(conn, events):
    entries = write_upsert_event(conn, R1, _event(events, R1, "evt_r1_001"))
    entries += write_retire_event(conn, _event(events, R2, "evt_r2_090"))
    run_id = save_log(conn, entries)
    assert (
        conn.execute("SELECT kind FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
        == "change_feed"
    )
    rows = conn.execute(
        "SELECT step, event_id, reason FROM recon_log WHERE run_id = ? ORDER BY log_id",
        (run_id,),
    ).fetchall()
    assert len(rows) == len(entries)
    assert {r["step"] for r in rows} == {"change_feed"}
    assert [r["event_id"] for r in rows][-1] == "evt_r2_090"


def test_missing_release_file_logs_one_row_and_writes_nothing(conn, events):
    event = dict(_event(events, R1, "evt_r1_002"), file="files/not-there.docx")
    entries = write_upsert_event(conn, R1, event)
    assert _reasons(entries) == [("file", "skipped: file missing from release")]
    assert entries[0].chosen.endswith("not-there.docx")
    assert (
        _count(conn, "SELECT COUNT(*) FROM document WHERE doc_id = 'OB-2026-21'") == 0
    )


def test_unknown_path_logs_one_row(conn, events):
    event = dict(_event(events, R1, "evt_r1_002"), target_path="teams/x/new.docx")
    entries = write_upsert_event(conn, R1, event)
    assert _reasons(entries) == [("file", "skipped: unknown path, quarantined")]
    assert entries[0].chosen == "teams/x/new.docx"


def test_log_entry_works_without_target_path_or_event_id():
    entry = log_entry({"action": "RENAME"}, "action", "skipped: unknown action")
    assert (entry.field, entry.reason, entry.event_id) == (
        "action",
        "skipped: unknown action",
        None,
    )


# --- write_changes_applied ---


def test_changes_applied_has_one_table_per_release_and_one_row_per_event(
    conn, events, tmp_path
):
    entries = []
    for release, evs in events.items():
        for event in evs:
            if event["action"] == "UPSERT":
                entries += write_upsert_event(conn, release, event)
            elif event["action"] == "RETIRE":
                entries += write_retire_event(conn, event)
            else:
                entries += write_delete_event(conn, event)
    out = tmp_path / "changes_applied.md"
    write_changes_applied(events, entries, 7, out)
    text = out.read_text()
    assert text.startswith("# Changes applied")
    assert "Run 7" in text
    assert [line for line in text.splitlines() if line.startswith("## ")] == [
        f"## {R1}",
        f"## {R2}",
        f"## {R3}",
    ]
    rows = [line for line in text.splitlines() if line.startswith("| evt_")]
    assert len(rows) == 7
    assert "nothing logged" not in text
    sop = next(r for r in rows if r.startswith("| evt_r1_001"))
    assert "CPS-SOP-211 v3" in sop and "superseded" in sop
    delete = next(r for r in rows if r.startswith("| evt_r2_091"))
    assert "Provisional Credit Procedure FINAL.docx" in delete


def test_changes_applied_escapes_pipes_in_values(tmp_path):
    event = {"event_id": "evt_p", "action": "UPSERT", "doc_id": "D-1", "version": 1}
    entry = log_entry(event, "title", "change_feed wins", "a | b", "c")
    out = tmp_path / "c.md"
    write_changes_applied({"release-01_x": [event]}, [entry], 1, out)
    row = next(line for line in out.read_text().splitlines() if "evt_p" in line)
    assert "a \\| b" in row
    assert row.count(" | ") == 4  # 5 cells, no extra columns
