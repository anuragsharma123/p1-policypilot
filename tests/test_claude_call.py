"""Real Claude calls through the agent (costs money).

Skipped by default; run on purpose with: uv run pytest -m llm
"""

import os
import sqlite3
from pathlib import Path

import pytest
from dotenv import load_dotenv

from policypilot.agent.agent import build_agent, run_config
from policypilot.agent.schemas import Prediction
from policypilot.agent.state import QuestionContext
from policypilot.eval.recall import findable, load_questions

load_dotenv()

REAL_DB = Path("out/policypilot.db")

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(
        not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"
    ),
    pytest.mark.skipif(not REAL_DB.exists(), reason="build out/policypilot.db first"),
]


def _question(qid: str) -> dict:
    return next(q for q in load_questions() if q["id"] == qid)


def _ask(q: dict) -> Prediction:
    """Send only the question text; as_of goes in the context, never the answer."""
    result = build_agent().invoke(
        {"messages": [{"role": "user", "content": q["question"]}]},
        context=QuestionContext(as_of=q["as_of"]),
        config=run_config(),
    )
    return result["structured_response"]


@pytest.fixture(scope="module")
def q001() -> tuple[dict, Prediction]:
    # one call for all the checks below
    q = _question("Q001")
    return q, _ask(q)


def test_agent_creation(q001):
    # the agent builds, runs Q001 end to end and hands back a structured answer
    _, structured_result = q001
    assert isinstance(structured_result, Prediction)
    assert structured_result.answer
    assert structured_result.refused is False


def test_q001_answer_has_the_deadline(q001):
    # reference: "Within 1 business day of receipt." (wording may differ)
    _, prediction = q001
    assert "1 business day" in prediction.answer.lower().replace("one", "1")


def test_q001_cites_an_expected_version(q001):
    q, prediction = q001
    expected = {(c["doc_id"], c["version"]) for c in q["citations"]}
    cited = {(c.doc_id, c.version) for c in prediction.citations}
    assert cited & expected


def test_q001_quotes_are_word_for_word(q001):
    # the grader rule: every quote must appear in the cited version
    _, prediction = q001
    assert prediction.citations
    with sqlite3.connect(REAL_DB) as conn:
        for c in prediction.citations:
            assert findable(conn, c.model_dump()), (
                f"not in {c.doc_id} v{c.version}: {c.quote}"
            )
