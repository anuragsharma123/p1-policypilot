"""Command line: one command to build the DB, one to ask a question.

    uv run policypilot ingest                 # corpus -> SQLite, then the change feed
    uv run policypilot ask "How quickly must Claims Intake acknowledge a claim?" --as-of 2026-11-23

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
    """Build the DB from the corpus (M1 + M2), then apply the change feed (M5)."""
    from policypilot.change_feed.change_feed import (
        apply_change_feed,
        write_changes_applied,
    )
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
    conn.close()
    return 0


def ask(question: str, as_of: str, db_path: Path, model: str | None) -> int:
    """Answer one question as of a date; print the checked answer as JSON."""
    from policypilot.agent import tools
    from policypilot.agent.agent import build_agent
    from policypilot.eval.run import answer_question, check_quotes, to_line

    if not db_path.exists():
        print(f"{db_path} not found; run `uv run policypilot ingest` first.")
        return 1
    tools.DB_PATH = str(db_path)
    agent = build_agent(model) if model else build_agent()
    q = {"id": "cli", "question": question, "as_of": as_of}
    prediction = answer_question(agent, q)
    conn = sqlite3.connect(db_path)
    checked, dropped = check_quotes(conn, prediction)
    conn.close()
    line = to_line(q, checked)
    print(json.dumps(line, indent=2, ensure_ascii=False))
    if dropped:
        print(f"({dropped} citation(s) dropped: quote not found word for word)")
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

    args = parser.parse_args(argv)
    if args.command == "ingest":
        return ingest(args.db, args.force, not args.no_changes)
    return ask(args.question, args.as_of, args.db, args.model)


if __name__ == "__main__":
    sys.exit(main())
