from policypilot.cli import main


def test_ingest_refuses_to_overwrite_an_existing_db(tmp_path, capsys):
    db = tmp_path / "policypilot.db"
    db.write_bytes(b"")
    assert main(["ingest", "--db", str(db)]) == 1
    assert "--force" in capsys.readouterr().out
    assert db.exists()


def test_ask_without_a_db_says_to_ingest_first(tmp_path, capsys):
    assert main(["ask", "Any question?", "--db", str(tmp_path / "none.db")]) == 1
    assert "policypilot ingest" in capsys.readouterr().out
