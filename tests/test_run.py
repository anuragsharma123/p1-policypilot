import pytest

from policypilot.agent.schemas import Citation, Prediction
from policypilot.eval.run import check_quotes
from policypilot.store.db import create_db

GOOD = Citation(doc_id="POL-1", version=1, quote="Acknowledge every claim within 1 business day.")
GOOD_2 = Citation(doc_id="POL-1", version=1, quote="Escalate fraud claims to the supervisor.")
INVENTED = Citation(doc_id="POL-1", version=1, quote="Acknowledge every claim within 5 days.")
WRONG_VERSION = Citation(doc_id="POL-1", version=2, quote=GOOD.quote)


@pytest.fixture
def conn(tmp_path):
    """One document, version 1 holds both real quotes; version 2 has other text."""
    conn = create_db(tmp_path / "small.db")
    conn.execute("INSERT INTO document VALUES ('POL-1', 'Policy', 'policy')")
    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from, valid_to)"
        " VALUES (?, 'POL-1', ?, ?, ?)",
        [("v1", 1, "2020-01-01", "2022-01-01"), ("v2", 2, "2022-01-01", None)],
    )
    conn.executemany(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES (?, ?, ?, ?)",
        [
            ("v1", 0, "Intake", "Acknowledge every claim within 1 business day. Log it."),
            ("v1", 1, "Fraud", "Escalate fraud claims to the supervisor."),
            ("v2", 0, "Intake", "Acknowledge every claim within 2 business days."),
        ],
    )
    yield conn
    conn.close()


def _prediction(citations: list[Citation], refused: bool = False) -> Prediction:
    return Prediction(answer="Within 1 business day.", citations=citations, refused=refused)


def test_all_quotes_real_keeps_everything(conn):
    prediction = _prediction([GOOD, GOOD_2])
    checked, dropped = check_quotes(conn, prediction)
    assert checked == prediction
    assert dropped == 0


def test_invented_quote_is_dropped_and_rest_kept(conn):
    checked, dropped = check_quotes(conn, _prediction([GOOD, INVENTED]))
    assert checked.citations == [GOOD]
    assert checked.refused is False
    assert checked.answer == "Within 1 business day."
    assert dropped == 1


def test_quote_from_another_version_is_dropped(conn):
    checked, dropped = check_quotes(conn, _prediction([GOOD, WRONG_VERSION]))
    assert checked.citations == [GOOD]
    assert dropped == 1


def test_all_quotes_fail_becomes_refusal(conn):
    checked, dropped = check_quotes(conn, _prediction([INVENTED, WRONG_VERSION]))
    assert checked.refused is True
    assert checked.citations == []
    assert checked.answer == "No verifiable source found in the policy documents."
    assert dropped == 2


def test_answer_without_citations_becomes_refusal(conn):
    checked, dropped = check_quotes(conn, _prediction([]))
    assert checked.refused is True
    assert dropped == 0


def test_claude_refusal_is_returned_as_is(conn):
    prediction = Prediction(answer="Not covered.", citations=[], refused=True)
    checked, dropped = check_quotes(conn, prediction)
    assert checked == prediction
    assert dropped == 0


def test_input_prediction_is_not_changed(conn):
    prediction = _prediction([GOOD, INVENTED])
    check_quotes(conn, prediction)
    assert prediction.citations == [GOOD, INVENTED]
    assert prediction.refused is False


def test_quote_check_ignores_spacing_and_bold(conn):
    loose = Citation(doc_id="POL-1", version=1, quote="Escalate  **fraud** claims\nto the supervisor.")
    checked, dropped = check_quotes(conn, _prediction([loose]))
    assert checked.citations == [loose]
    assert dropped == 0


def test_quote_check_is_case_sensitive(conn):
    shouted = Citation(doc_id="POL-1", version=1, quote="ESCALATE fraud claims to the supervisor.")
    checked, dropped = check_quotes(conn, _prediction([GOOD, shouted]))
    assert checked.citations == [GOOD]
    assert dropped == 1
