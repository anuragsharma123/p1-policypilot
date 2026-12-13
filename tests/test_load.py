import pytest

from policypilot.ingest.pipeline import run_baseline
from policypilot.store.db import create_db
from policypilot.store.load import load


def fake_embed_chunks(texts: list[str]) -> list[bytes]:
    """Stand-in for the real model: one 1,536-byte BLOB (384 zero float32) per text."""
    return [bytes(1536) for _ in texts]


@pytest.fixture(scope="module")
def loaded_db(tmp_path_factory):
    # the real model takes 6+ minutes on the corpus; it is tested in
    # test_embedding.py (small inputs) and test_load_slow.py (pytest -m slow)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("policypilot.store.load.embed_chunks", fake_embed_chunks)
        conn = create_db(tmp_path_factory.mktemp("db") / "policypilot.db")
        load(conn, *run_baseline())
    yield conn
    conn.close()


def _count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_one_baseline_run(loaded_db):
    assert _count(loaded_db, "runs") == 1
    kind = loaded_db.execute("SELECT kind FROM runs").fetchone()[0]
    assert kind == "baseline"


def test_recon_log_count(loaded_db):
    assert _count(loaded_db, "recon_log") == 53


def test_recon_log_rows_belong_to_the_run(loaded_db):
    run_id = loaded_db.execute("SELECT run_id FROM runs").fetchone()[0]
    other = loaded_db.execute(
        "SELECT COUNT(*) FROM recon_log WHERE run_id != ?", (run_id,)
    ).fetchone()[0]
    assert other == 0


def test_recon_log_reasons(loaded_db):
    rows = loaded_db.execute(
        "SELECT field, reason, COUNT(*) FROM recon_log GROUP BY field, reason"
    ).fetchall()
    assert {(f, r): n for f, r, n in rows} == {
        ("title", "disagree"): 24,
        ("version", "default"): 21,
        ("record", "file_only"): 6,
        ("valid_from", "missing"): 1,
        ("owner", "disagree"): 1,
    }


def test_document_load(loaded_db):
    assert _count(loaded_db, "document") == 311


def test_physical_file_load(loaded_db):
    assert _count(loaded_db, "physical_file") == 496


def test_versions_load(loaded_db):
    assert _count(loaded_db, "versions") == 486


def test_document_check_latest_title(loaded_db):
    title = loaded_db.execute(
        "SELECT title FROM document WHERE doc_id = ?", ("REG-CC-229.11",)
    ).fetchone()[0]
    assert title == "§ 229.11 Adjustment of dollar amounts."


def test_physical_file_unofficial_file(loaded_db):
    count = loaded_db.execute(
        "SELECT COUNT(DISTINCT file_id) FROM physical_file where is_official = 0",
    ).fetchone()[0]
    assert count == 9


def test_data_in_version(loaded_db):
    row = loaded_db.execute(
        "SELECT valid_to FROM versions where doc_id = ? and version= ?",
        ("DOP-201", 2),
    ).fetchone()[0]
    assert row == "2023-06-05"


def test_not_null_in_version(loaded_db):
    count = loaded_db.execute(
        "SELECT COUNT(*) FROM physical_file WHERE version_id IS NOT NULL"
    ).fetchone()[0]
    assert count == 487


def test_null_in_version(loaded_db):
    count = loaded_db.execute(
        "SELECT COUNT(*) FROM physical_file WHERE version_id IS NULL"
    ).fetchone()[0]
    assert count == 9


def test_supersede_data_in_version(loaded_db):
    count = loaded_db.execute(
        "SELECT COUNT(*) FROM versions WHERE supersedes_version_id IS NOT NULL"
    ).fetchone()[0]
    assert count == 210  # 35 renames + 175 same-doc links


def test_every_later_version_links_to_its_previous_one(loaded_db):
    unlinked = loaded_db.execute(
        "SELECT doc_id, version FROM versions"
        " WHERE version > 1 AND supersedes_version_id IS NULL ORDER BY doc_id"
    ).fetchall()
    # the earlier versions of these two spreadsheets are not in the corpus
    assert unlinked == [("XLS-APPROVAL", 2), ("XLS-ESC-v4", 4)]


def test_supersede_data_in_version_to_right_file(loaded_db):
    row = loaded_db.execute(
        "SELECT supersedes_version_id FROM versions WHERE doc_id = 'CPS-SOP-201' AND version = 1"
    ).fetchone()[0]
    assert row is not None


def test_chunks_count(loaded_db):
    assert _count(loaded_db, "chunks") == 8019


def test_chunks_cover_versions_with_text(loaded_db):
    # 486 versions minus 28 with no body text (scanned, xlsx, pptx, "[Reserved]" regs)
    n = loaded_db.execute("SELECT COUNT(DISTINCT version_id) FROM chunks").fetchone()[0]
    assert n == 458


def test_chunks_link_to_existing_versions(loaded_db):
    assert loaded_db.execute("PRAGMA foreign_key_check(chunks)").fetchall() == []


def test_every_chunk_has_an_embedding(loaded_db):
    rows = loaded_db.execute(
        "SELECT COUNT(*), SUM(embedding IS NULL), MIN(length(embedding)),"
        " MAX(length(embedding)) FROM chunks"
    ).fetchone()
    assert rows == (8019, 0, 1536, 1536)  # 384 float32 each


def test_chunks_of_cps_sop_228(loaded_db):
    rows = loaded_db.execute(
        "SELECT c.seq, c.heading, c.text FROM chunks c"
        " JOIN versions v ON v.version_id = c.version_id"
        " WHERE v.doc_id = 'CPS-SOP-228' AND v.version = 1"
        " ORDER BY c.seq"
    ).fetchall()
    assert len(rows) == 28
    title = "CPS-SOP-228 — Escalating Disputes to Complaints"
    assert rows[0][:2] == (0, f"{title} > Document Control")
    assert rows[0][2].startswith("| Field | Value |\n| Document ID | CPS-SOP-228 |")
    assert rows[1][:2] == (1, f"{title} > 1 Purpose")
