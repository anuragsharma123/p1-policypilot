"""Recall@k of a search function on the eval questions (Design_Notes rule 14).

A citation counts as found when one of the top k hits has the same
(doc_id, version) and its text contains the citation's quote. Run with:

    uv run python -m policypilot.search.recall [k]
"""

import json
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

from policypilot.model import Hit
from policypilot.search.search import vector_search

QUESTIONS = Path("eval/questions_public.jsonl")
DB = Path("out/policypilot.db")


def normalize(text: str) -> str:
    """Drop markdown bold/code marks and collapse whitespace, for quote matching."""
    return " ".join(text.replace("**", "").replace("`", "").split())


def load_questions(path: Path = QUESTIONS) -> list[dict]:
    """Read the eval questions (one JSON object per line)."""
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def citation_found(hits: list[Hit], citation: dict) -> bool:
    """True when a hit is the cited (doc_id, version) and contains the quote."""
    quote = normalize(citation["quote"])
    return any(
        h.doc_id == citation["doc_id"]
        and h.version == citation["version"]
        and quote in normalize(h.text)
        for h in hits
    )


def findable(conn: sqlite3.Connection, citation: dict) -> bool:
    """True when the quote is in some chunk of the cited version at all.

    Citations that are not findable (scanned PDFs, versions not ingested yet)
    can never be found by any search; they set the ceiling for recall.
    """
    rows = conn.execute(
        "SELECT c.text FROM chunks c JOIN versions v ON v.version_id = c.version_id"
        " WHERE v.doc_id = ? AND v.version = ?",
        (citation["doc_id"], citation["version"]),
    ).fetchall()
    quote = normalize(citation["quote"])
    return any(quote in normalize(text) for (text,) in rows)


def recall_at_k(
    conn: sqlite3.Connection,
    questions: list[dict],
    k: int = 5,
    search: Callable[..., list[Hit]] = vector_search,
) -> dict[str, int]:
    """Count questions and citations found in the top k of `search`.

    question_hit: at least one of the question's citations was found.
    Questions with no citations are skipped.
    """
    counts = {
        "questions": 0,
        "question_hit": 0,
        "citations": 0,
        "findable": 0,
        "found": 0,
    }
    for q in questions:
        if not q["citations"]:
            continue
        hits = search(conn, q["question"], q["as_of"], k=k)
        found = [citation_found(hits, c) for c in q["citations"]]
        counts["questions"] += 1
        counts["question_hit"] += any(found)
        counts["citations"] += len(found)
        counts["found"] += sum(found)
        counts["findable"] += sum(findable(conn, c) for c in q["citations"])
    return counts


if __name__ == "__main__":
    k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    conn = sqlite3.connect(DB)
    c = recall_at_k(conn, load_questions(), k=k)
    print(f"recall@{k}")
    print(
        f"  questions with a cited chunk in top {k}: {c['question_hit']}/{c['questions']}"
    )
    print(
        f"  citations found: {c['found']}/{c['citations']}"
        f" (findable at all: {c['findable']})"
    )
