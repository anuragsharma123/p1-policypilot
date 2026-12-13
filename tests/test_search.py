import sqlite3
from pathlib import Path

import numpy as np
import pytest

from policypilot.eval.recall import (
    citation_found,
    load_questions,
    normalize,
    recall_at_k,
)
from policypilot.model import Hit
from policypilot.search.search import in_force_chunks, vector_search
from policypilot.store.db import create_db

REAL_DB = Path("out/policypilot.db")
Q001 = "How quickly must Claims Intake acknowledge a new dispute claim to the customer?"
Q001_QUOTE = (
    "Claims Intake must acknowledge every claim to the customer"
    " within 1 business day of receipt."
)


# --- tiny hand-made DB: exact control over dates and vectors ---


def _vec(*values: float) -> np.ndarray:
    """A 384-dim unit vector built from the given first values (rest zero)."""
    v = np.zeros(384, dtype=np.float32)
    v[: len(values)] = values
    return v / np.linalg.norm(v)


@pytest.fixture
def small_db(tmp_path, monkeypatch):
    conn = create_db(tmp_path / "small.db")
    conn.execute("INSERT INTO document VALUES ('POL-1', 'Policy', 'policy')")
    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from, valid_to)"
        " VALUES (?, 'POL-1', ?, ?, ?)",
        [
            ("v1", 1, "2019-01-01", "2021-01-01"),  # closed
            ("v2", 2, "2021-01-01", None),  # current
            ("v3", 3, None, None),  # no valid_from: never in force
        ],
    )
    conn.executemany(
        "INSERT INTO chunks (version_id, seq, heading, text, embedding)"
        " VALUES (?, ?, ?, ?, ?)",
        [
            ("v1", 0, "Old", "old rule", _vec(1, 0).tobytes()),
            ("v2", 0, "New", "close match", _vec(1, 0.1).tobytes()),
            ("v2", 1, "New", "middle match", _vec(1, 1).tobytes()),
            ("v2", 2, "New", "far match", _vec(0, 1).tobytes()),
            ("v3", 0, "Undated", "undated", _vec(1, 0).tobytes()),
        ],
    )
    # the "question" always points along axis 0, so no model is needed
    monkeypatch.setattr(
        "policypilot.search.search.embed_query", lambda question: _vec(1, 0)
    )
    yield conn
    conn.close()


def _versions(rows: list[tuple]) -> set[int]:
    return {row[1] for row in rows}


def test_in_force_old_version_inside_its_window(small_db):
    assert _versions(in_force_chunks(small_db, "2020-06-01")) == {1}


def test_in_force_valid_to_day_belongs_to_the_new_version(small_db):
    # 2021-01-01 is v1's valid_to and v2's valid_from: v1 out (<), v2 in (<=)
    assert _versions(in_force_chunks(small_db, "2021-01-01")) == {2}


def test_in_force_open_version_stays_in_force(small_db):
    assert _versions(in_force_chunks(small_db, "2030-01-01")) == {2}


def test_in_force_before_any_version_is_empty(small_db):
    assert in_force_chunks(small_db, "2010-01-01") == []


def test_version_without_valid_from_is_never_in_force(small_db):
    for as_of in ("2010-01-01", "2020-06-01", "2030-01-01"):
        assert 3 not in _versions(in_force_chunks(small_db, as_of))


def test_in_force_row_has_embedding_last(small_db):
    row = in_force_chunks(small_db, "2020-06-01")[0]
    assert row[:5] == ("POL-1", 1, "Old", 0, "old rule")
    assert len(row[5]) == 384 * 4


def test_vector_search_orders_by_score(small_db):
    hits = vector_search(small_db, "q", "2025-01-01", max_per_doc=None)
    assert [h.text for h in hits] == ["close match", "middle match", "far match"]
    assert hits[0].score > hits[1].score > hits[2].score
    assert all(isinstance(h, Hit) and h.version == 2 for h in hits)


def test_vector_search_keeps_at_most_two_chunks_per_document(small_db):
    # all 3 in-force chunks belong to POL-1: the cap keeps its 2 best
    hits = vector_search(small_db, "q", "2025-01-01")
    assert [h.text for h in hits] == ["close match", "middle match"]


def test_vector_search_cap_can_be_changed(small_db):
    assert len(vector_search(small_db, "q", "2025-01-01", max_per_doc=1)) == 1


def test_vector_search_k_limits_hits(small_db):
    assert len(vector_search(small_db, "q", "2025-01-01", k=1)) == 1


def test_vector_search_uses_only_in_force_versions(small_db):
    # v1's chunk is a perfect match but is closed by 2025
    hits = vector_search(small_db, "q", "2025-01-01")
    assert "old rule" not in [h.text for h in hits]
    assert vector_search(small_db, "q", "2020-06-01")[0].text == "old rule"


def test_vector_search_nothing_in_force_gives_empty_list(small_db):
    assert vector_search(small_db, "q", "2010-01-01") == []


# --- recall helpers ---


def test_normalize_drops_markdown_and_extra_spaces():
    assert normalize("**Must**  post\n`10` days") == "Must post 10 days"


def test_citation_found_needs_same_version_and_quote():
    hit = Hit("POL-1", 2, "h", 0, "Provisional credit within **10** days.", 0.9)
    cite = {"doc_id": "POL-1", "version": 2, "quote": "within 10 days"}
    assert citation_found([hit], cite)
    assert not citation_found([hit], {**cite, "version": 1})
    assert not citation_found([hit], {**cite, "quote": "within 5 days"})


# --- the real DB built from the corpus (skipped if it has not been built) ---

needs_real_db = pytest.mark.skipif(
    not REAL_DB.exists(), reason="build out/policypilot.db first (see Ingestion.md)"
)


@pytest.fixture(scope="module")
def real_db():
    conn = sqlite3.connect(REAL_DB)
    yield conn
    conn.close()


@needs_real_db
def test_get_all_chunk(real_db):
    rows = in_force_chunks(real_db, "2026-11-23")
    assert len(rows) == 3269


@needs_real_db
def test_as_of_picks_pol_001_v2_in_2021(real_db):
    # Design_Notes rule 6: a 2021 case is judged by POL-001 v2, not v4
    rows = in_force_chunks(real_db, "2021-01-12")
    assert {r[1] for r in rows if r[0] == "POL-001"} == {2}


@needs_real_db
def test_search_vectors(real_db):
    hits = vector_search(real_db, Q001, "2026-11-23")
    assert len(hits) == 5
    assert [(h.doc_id, h.version) for h in hits[:2]] == [
        ("CPS-SOP-201", 1),
        ("CPS-SOP-225", 1),
    ]
    assert Q001_QUOTE in hits[0].text
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


@needs_real_db
def test_recall_at_5_baseline(real_db):
    # vector-only baseline (2026-12-10): 59/110 questions, 83/196 citations
    # (176 findable). Hybrid search must beat this (Design_Notes rule 14).
    # After the M5 change feed (2026-12-12) the DB holds CPS-SOP-211 v3,
    # OB-2026-21 and MEMO-2026-11, so 3 more key citations are findable.
    # Found goes 83 -> 82: Q049 now finds OB-2026-21 v3 (+1), but for Q048
    # (as_of 11-26) all top 5 hits are OB-2026-21 v1, crowding out
    # CPS-SOP-211 v2 and EML-014 (-2).
    # With at most 2 chunks per document (2026-12-13): 61 questions, 86
    # citations found (cap 1: 58/85, cap 3: 60/84, no cap: 59/82); Q048 gets
    # CPS-SOP-211 v2 back into its top 5.
    c = recall_at_k(real_db, load_questions(), k=5)
    assert c["questions"] == 110
    assert c["findable"] == 179
    assert c["question_hit"] >= 61
    assert c["found"] >= 86


@needs_real_db
def test_q048_cap_lets_the_rule_in_force_back_into_the_top_5(real_db):
    # as of 2026-11-26 the bulletin announcing $500 must not crowd out
    # CPS-SOP-211 v2, the procedure actually in force
    q = next(q for q in load_questions() if q["id"] == "Q048")
    hits = vector_search(real_db, q["question"], q["as_of"])
    assert ("CPS-SOP-211", 2) in {(h.doc_id, h.version) for h in hits}
    assert sum(h.doc_id == "OB-2026-21" for h in hits) <= 2
