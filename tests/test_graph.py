"""Document graph: extract_links on text, load_links on a small DB, and the
related_documents tool (in force on the question's date)."""

from types import SimpleNamespace

import pytest

from policypilot.agent.state import QuestionContext
from policypilot.agent.tools import related_documents
from policypilot.ingest.graph import extract_links, load_links
from policypilot.store.db import create_db

KNOWN = {"OB-2026-21", "CPS-SOP-211", "DOP-211", "POL-001", "REG-E-1005.11"}


# extract_links


def test_finds_doc_ids_and_regulation_sections():
    text = "This bulletin updates CPS-SOP-211 under 12 CFR 1005.11(c). See POL-001."
    assert extract_links("OB-2026-21", text, KNOWN) == [
        ("CPS-SOP-211", "changes"),
        ("POL-001", "mentions"),
        ("REG-E-1005.11", "cites_regulation"),
    ]


@pytest.mark.parametrize(
    "sentence, kind",
    [
        ("It supersedes DOP-211.", "supersedes"),
        ("It replaced DOP-211.", "supersedes"),
        ("DOP-211 is retired.", "retires"),
        ("This memorandum supplements DOP-211.", "changes"),
        ("Staff follow DOP-211.", "mentions"),
    ],
)
def test_kind_comes_from_the_verb_in_the_same_sentence(sentence, kind):
    assert extract_links("POL-001", sentence, KNOWN) == [("DOP-211", kind)]


def test_strongest_verb_wins():
    text = "CPS-SOP-211 supersedes and updates DOP-211."
    assert ("DOP-211", "supersedes") in extract_links("POL-001", text, KNOWN)


def test_verb_in_another_sentence_does_not_count():
    text = "The threshold was updated. Staff follow DOP-211."
    assert extract_links("POL-001", text, KNOWN) == [("DOP-211", "mentions")]


def test_unknown_ids_self_and_missing_sections_are_dropped():
    text = "OB-2026-21 covers COVID-19, SOP-212 and 1005.99 for DOP-211."
    assert extract_links("OB-2026-21", text, KNOWN) == [("DOP-211", "mentions")]


def test_each_link_once():
    text = "See POL-001. Again, see POL-001 and POL-001."
    assert extract_links("DOP-211", text, KNOWN) == [("POL-001", "mentions")]


# load_links + related_documents on a small DB


@pytest.fixture
def db(tmp_path):
    """OB v1 (2026-11-25 -> open) changes CPS-SOP-211; CPS-SOP-211 v2 cites
    Reg E and mentions POL-001; the regulation's own text is never a source."""
    path = tmp_path / "g.db"
    conn = create_db(path)
    conn.executemany(
        "INSERT INTO document VALUES (?, ?, ?)",
        [
            ("OB-2026-21", "Bulletin", "memo"),
            ("CPS-SOP-211", "Provisional credit", "procedure"),
            ("POL-001", "Policy", "policy"),
            ("REG-E-1005.11", "Reg E 1005.11", "law"),
        ],
    )
    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from, valid_to)"
        " VALUES (?, ?, ?, ?, ?)",
        [
            ("ob1", "OB-2026-21", 1, "2026-11-25", None),
            ("sop2", "CPS-SOP-211", 2, "2024-01-01", None),
            ("pol1", "POL-001", 1, "2020-01-01", None),
            ("reg1", "REG-E-1005.11", 1, "2017-01-01", None),
        ],
    )
    conn.executemany(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES (?, ?, ?, ?)",
        [
            ("ob1", 0, "", "This memorandum supplements CPS-SOP-211."),
            ("ob1", 1, "", "It also supplements CPS-SOP-211."),
            ("sop2", 0, "", "Follow POL-001 and 12 CFR 1005.11(c)."),
            ("reg1", 0, "", "See 1005.11 and POL-001."),
        ],
    )
    conn.commit()
    yield path, conn
    conn.close()


def test_load_links_stores_each_link_once_and_skips_regulations(db):
    _, conn = db
    assert load_links(conn) == 3
    rows = conn.execute(
        "SELECT v.doc_id, l.to_doc_id, l.kind FROM links l"
        " JOIN versions v ON v.version_id = l.from_version_id ORDER BY 1, 2"
    ).fetchall()
    assert rows == [
        ("CPS-SOP-211", "POL-001", "mentions"),
        ("CPS-SOP-211", "REG-E-1005.11", "cites_regulation"),
        ("OB-2026-21", "CPS-SOP-211", "changes"),
    ]


def test_load_links_can_run_again(db):
    _, conn = db
    assert load_links(conn) == load_links(conn) == 3


def _related(path, doc_id, as_of):
    ctx = QuestionContext(as_of=as_of, db_path=str(path))
    return related_documents.func(doc_id, SimpleNamespace(context=ctx))


def test_tool_shows_who_changes_it_and_what_it_refers_to(db):
    path, conn = db
    load_links(conn)
    out = _related(path, "CPS-SOP-211", "2026-11-26")
    assert "OB-2026-21 v1 (changes)" in out
    assert "Refers to: REG-E-1005.11 (cites_regulation); mentions 1 others" in out


def test_tool_hides_links_from_versions_not_yet_in_force(db):
    path, conn = db
    load_links(conn)
    out = _related(path, "CPS-SOP-211", "2026-11-20")  # before the bulletin
    assert "OB-2026-21" not in out


def test_tool_lists_who_cites_a_regulation(db):
    path, conn = db
    load_links(conn)
    assert "Cited by: CPS-SOP-211 v2" in _related(path, "REG-E-1005.11", "2026-11-26")


def test_tool_says_when_there_are_no_links(db):
    path, conn = db
    load_links(conn)
    assert _related(path, "NOPE-1", "2026-11-26") == "No links for NOPE-1 on 2026-11-26"


def test_tool_shows_the_model_only_doc_id():
    assert set(related_documents.args) == {"doc_id"}
