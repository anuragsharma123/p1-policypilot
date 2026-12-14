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


def test_eval_without_a_db_says_to_ingest_first(tmp_path, capsys):
    assert main(["eval", "--db", str(tmp_path / "none.db")]) == 1
    assert "policypilot ingest" in capsys.readouterr().out


def _fake_run_batch(calls, total=117):
    """Stand-in for run_batch: records each call and appends `n` fake lines."""

    def run_batch(n, out_path, db_path):
        calls.append((n, out_path, db_path))
        done = len(out_path.read_text().splitlines()) if out_path.exists() else 0
        with out_path.open("a") as f:
            for i in range(done, min(done + n, total)):
                f.write(f'{{"id": "Q{i:03d}"}}\n')

    return run_batch


def test_eval_runs_one_batch_by_default(tmp_path, monkeypatch):
    from policypilot.eval import run

    calls = []
    monkeypatch.setattr(run, "run_batch", _fake_run_batch(calls))
    db, out = tmp_path / "p.db", tmp_path / "pred.jsonl"
    db.write_bytes(b"")
    assert main(["eval", "--db", str(db), "--out", str(out)]) == 0
    assert calls == [(20, out, db)]


def test_eval_stops_when_every_question_is_answered(tmp_path, monkeypatch, capsys):
    from policypilot.eval import run

    calls = []
    monkeypatch.setattr(run, "run_batch", _fake_run_batch(calls))
    db, out = tmp_path / "p.db", tmp_path / "pred.jsonl"
    db.write_bytes(b"")
    args = ["eval", "--db", str(db), "--out", str(out), "--batch", "50"]
    assert main([*args, "--batches", "10"]) == 0
    assert len(calls) == 3  # 50 + 50 + 17 = 117, then it stops
    assert "All 117 questions answered" in capsys.readouterr().out


def test_changes_without_a_db_says_to_ingest_first(tmp_path, capsys):
    assert main(["changes", "--db", str(tmp_path / "none.db")]) == 1
    assert "policypilot ingest" in capsys.readouterr().out
