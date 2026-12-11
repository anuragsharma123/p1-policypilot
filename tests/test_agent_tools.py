import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from policypilot.agent.state import QuestionContext
from policypilot.agent.tools import search_policies
from policypilot.search.search import vector_search

REAL_DB = Path("out/policypilot.db")
Q001_QUERY = (
    "How quickly must Claims Intake acknowledge a new dispute claim to the customer?"
)
Q001_QUOTE = (
    "Claims Intake must acknowledge every claim to the customer"
    " within 1 business day of receipt."
)

pytestmark = pytest.mark.skipif(
    not REAL_DB.exists(), reason="build out/policypilot.db first (see Ingestion.md)"
)


def _runtime(as_of: str) -> SimpleNamespace:
    """Stand-in for the ToolRuntime create_agent injects: only .context is read."""
    return SimpleNamespace(context=QuestionContext(as_of=as_of))


def _search(query: str, context_as_of: str, as_of: str | None = None) -> str:
    """Call the function behind @tool directly, with no agent and no model."""
    return search_policies.func(query, _runtime(context_as_of), as_of)


def _hits(query: str, as_of: str):
    """What vector_search returns for this date: the expected tool content."""
    with sqlite3.connect(REAL_DB) as conn:
        return vector_search(conn, query, as_of, k=5)


def _shows(output: str, hit) -> bool:
    """True when the hit's text appears in the tool output."""
    return hit.text in output


def test_model_sees_only_query_and_as_of():
    # runtime is injected by LangChain and must not be visible to Claude
    assert set(search_policies.args) == {"query", "as_of"}


def test_tool_has_a_description():
    assert search_policies.description.strip()
    assert not search_policies.description.startswith('"')


def test_uses_the_context_date_by_default():
    out = _search(Q001_QUERY, "2026-11-23")
    assert "CPS-SOP-201" in out


def test_quote_is_copyable_word_for_word():
    assert Q001_QUOTE in _search(Q001_QUERY, "2026-11-23")


POL_QUERY = "provisional credit deadline for a Regulation E claim"


def test_context_date_gives_the_hits_in_force_then():
    out = _search(POL_QUERY, "2021-01-12")
    assert all(_shows(out, h) for h in _hits(POL_QUERY, "2021-01-12"))


def test_as_of_argument_overrides_the_context_date():
    # Claude passes as_of for "when did it start" questions (e.g. Q046)
    out = _search(POL_QUERY, "2021-01-12", "2026-11-23")
    later = _hits(POL_QUERY, "2026-11-23")
    only_earlier = [h for h in _hits(POL_QUERY, "2021-01-12") if h not in later]
    assert only_earlier  # the two dates really give different results
    assert all(_shows(out, h) for h in later)
    assert not any(_shows(out, h) for h in only_earlier)


def test_nothing_in_force_names_the_searched_date():
    out = _search("anything", "2010-01-01")
    assert "2010-01-01" in out
    assert "None" not in out


def test_each_hit_has_a_header_then_its_full_text():
    out = _search(Q001_QUERY, "2026-11-23")
    lines = out.splitlines()
    for hit in _hits(Q001_QUERY, "2026-11-23"):
        # the text starts on its own line, unchanged
        first_line = hit.text.splitlines()[0]
        assert first_line in lines
        # the line just before it names the document and version to cite
        header = lines[lines.index(first_line) - 1]
        assert hit.doc_id in header
        assert str(hit.version) in header


def test_no_score_or_field_names_mixed_into_the_text():
    out = _search(Q001_QUERY, "2026-11-23")
    assert "score=" not in out
    assert "text=" not in out
