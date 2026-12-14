"""Command line: build the DB, apply changes, ask one question, or run the eval.

    uv run policypilot ingest                 # corpus -> SQLite, then the change feed
    uv run policypilot changes --db out/demo.db   # apply the releases to an existing DB
    uv run policypilot ask "How quickly must Claims Intake acknowledge a claim?" --as-of 2026-11-23
    uv run policypilot eval --batches 6       # 117 public questions, 20 per batch

Run from the repository root (data paths are relative).
"""

import argparse
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

DEFAULT_DB = Path("out/policypilot.db")


def ingest(db_path: Path, force: bool, with_changes: bool) -> int:
    """Build the DB from the corpus (M1 + M2), apply the change feed (M5), then link documents."""
    from policypilot.change_feed.change_feed import (
        apply_change_feed,
        write_changes_applied,
    )
    from policypilot.ingest.graph import load_links
    from policypilot.ingest.pipeline import run_baseline
    from policypilot.store.db import create_db
    from policypilot.store.load import load

    if db_path.exists():
        if not force:
            print(f"{db_path} already exists; use --force to rebuild it.")
            return 1
        db_path.unlink()
    print("Ingesting the corpus and embedding chunks (about 4 minutes)...")
    conn = create_db(db_path)
    load(conn, *run_baseline())
    print(f"Baseline loaded into {db_path}.")
    if with_changes:
        events, entries, run_id = apply_change_feed(conn)
        write_changes_applied(events, entries, run_id)
        print(f"Change feed applied: run {run_id}, {len(entries)} log rows.")
    print(f"Document graph: {load_links(conn)} links.")
    conn.close()
    return 0


def apply_changes(db_path: Path, out: Path) -> int:
    """Apply the change releases to an existing DB (no rebuild) and write the log.

    For a demo: `ingest --no-changes`, ask, `changes`, ask again. Re-applying
    is safe: events already applied are logged as such and change nothing.
    """
    from policypilot.change_feed.change_feed import (
        apply_change_feed,
        write_changes_applied,
    )
    from policypilot.ingest.graph import load_links
    from policypilot.store.db import create_db

    if not db_path.exists():
        print(f"{db_path} not found; run `uv run policypilot ingest` first.")
        return 1
    conn = create_db(db_path)  # schema is IF NOT EXISTS: adds any new table
    events, entries, run_id = apply_change_feed(conn)
    n_links = load_links(conn)
    conn.close()
    write_changes_applied(events, entries, run_id, out)
    n_events = sum(len(e) for e in events.values())
    print(
        f"Applied {len(events)} releases ({n_events} events) to {db_path}:"
        f" run {run_id}, {len(entries)} log rows, {n_links} document links."
        f" Log: {out}"
    )
    for e in entries:
        print(f"  {e.event_id}  {e.field}: {e.reason}")
    return 0


def ask(question: str, as_of: str, db_path: Path, model: str | None) -> int:
    """Answer one question as of a date; print the checked answer as JSON."""
    from policypilot.agent.agent import build_agent
    from policypilot.eval.run import answer_question, check_quotes, to_line

    if not db_path.exists():
        print(f"{db_path} not found; run `uv run policypilot ingest` first.")
        return 1
    agent = build_agent(model) if model else build_agent()
    q = {"id": "cli", "question": question, "as_of": as_of}
    prediction = answer_question(agent, q, str(db_path))
    conn = sqlite3.connect(db_path)
    checked, dropped = check_quotes(conn, prediction)
    conn.close()
    line = to_line(q, checked)
    print(json.dumps(line, indent=2, ensure_ascii=False))
    if dropped:
        print(f"({dropped} citation(s) dropped: quote not found word for word)")
    return 0


def run_eval(batch: int, batches: int, out: Path, db_path: Path) -> int:
    """Answer the public questions in batches of `batch`, at most `batches` batches.

    Resumes from `out` (answered ids are skipped) and stops early when every
    question is answered. One batch at a time is the default, so each batch
    can be checked before more API calls are made.
    """
    from policypilot.eval.run import QUESTIONS, read_jsonl, run_batch

    if not db_path.exists():
        print(f"{db_path} not found; run `uv run policypilot ingest` first.")
        return 1
    total = len(read_jsonl(QUESTIONS))
    for _ in range(batches):
        answered = len(read_jsonl(out)) if out.exists() else 0
        if answered >= total:
            print(f"All {total} questions answered in {out}.")
            break
        run_batch(n=batch, out_path=out, db_path=db_path)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="policypilot")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="build out/policypilot.db")
    p_ingest.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_ingest.add_argument("--force", action="store_true", help="rebuild an existing DB")
    p_ingest.add_argument(
        "--no-changes", action="store_true", help="skip the change feed releases"
    )

    p_ask = sub.add_parser("ask", help="answer one question")
    p_ask.add_argument("question")
    p_ask.add_argument("--as-of", default=date.today().isoformat())
    p_ask.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_ask.add_argument(
        "--model", help="e.g. anthropic:claude-sonnet-5-5 (default: Haiku)"
    )

    p_eval = sub.add_parser("eval", help="answer the public questions in batches")
    p_eval.add_argument("--batch", type=int, default=20, help="questions per batch")
    p_eval.add_argument(
        "--batches", type=int, default=1, help="how many batches to run (default 1)"
    )
    p_eval.add_argument(
        "--out", type=Path, default=Path("submission/predictions.jsonl")
    )
    p_eval.add_argument("--db", type=Path, default=DEFAULT_DB)

    p_changes = sub.add_parser(
        "changes", help="apply the change releases to an existing DB"
    )
    p_changes.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_changes.add_argument(
        "--out", type=Path, default=Path("submission/changes_applied.md")
    )

    args = parser.parse_args(argv)
    if args.command == "ingest":
        return ingest(args.db, args.force, not args.no_changes)
    if args.command == "changes":
        return apply_changes(args.db, args.out)
    if args.command == "eval":
        return run_eval(args.batch, args.batches, args.out, args.db)
    return ask(args.question, args.as_of, args.db, args.model)


if __name__ == "__main__":
    sys.exit(main())
