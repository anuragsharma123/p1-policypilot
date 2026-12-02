import sqlite3

import pytest

from policypilot.store.db import create_db


def _table_exits(conn, name):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def test_physical_file_table_exists(
    tmp_path,
):
    conn = create_db(tmp_path / "t.db")
    assert _table_exits(conn, "physical_file")


def test_document_table_exists(
    tmp_path,
):
    conn = create_db(tmp_path / "t.db")
    assert _table_exits(conn, "document")


def test_versions_table_exists(
    tmp_path,
):
    conn = create_db(tmp_path / "t.db")
    assert _table_exits(conn, "versions")


def test_recon_log_table_exists(
    tmp_path,
):
    conn = create_db(tmp_path / "t.db")
    assert _table_exits(conn, "recon_log")


def test_runs_table_exists(
    tmp_path,
):
    conn = create_db(tmp_path / "t.db")
    assert _table_exits(conn, "runs")


def test_foreign_keys_enforced(tmp_path):
    conn = create_db(tmp_path / "t.db")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO versions(version_id, doc_id, version) VALUES ('v1', 'NOPE', 1)"
        )
    conn.close()
