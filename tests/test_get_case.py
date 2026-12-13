"""get_case: one case, its disputed transaction and its events, read-only.

Most tests use a tiny case DB built in tmp_path; the last ones check a real
case in data/db/harborline_disputes.sqlite when it is present.
"""

import sqlite3
from pathlib import Path

import pytest

from policypilot.agent import tools
from policypilot.agent.tools import get_case

REAL_CASE_DB = Path("data/db/harborline_disputes.sqlite")


@pytest.fixture
def case_db(tmp_path, monkeypatch):
    """A case DB with one case (two events, given out of date order) and
    one case whose transaction is missing."""
    path = tmp_path / "cases.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE dispute_cases (case_id TEXT PRIMARY KEY, txn_id TEXT,
            notice_date DATE, coverage_note TEXT, reversal_date DATE);
        CREATE TABLE transactions (txn_id TEXT PRIMARY KEY, amount NUMERIC,
            channel TEXT);
        CREATE TABLE case_events (event_id TEXT PRIMARY KEY, case_id TEXT,
            event_date DATE, event_type TEXT, actor TEXT, detail TEXT);
        INSERT INTO dispute_cases VALUES
            ('HL-2025-000001', 'T1', '2025-03-03', 'Electronic fund transfer', NULL),
            ('HL-2025-000002', 'T-MISSING', '2025-04-01', NULL, NULL);
        INSERT INTO transactions VALUES ('T1', -250, 'WIRE');
        INSERT INTO case_events VALUES
            ('E2', 'HL-2025-000001', '2025-03-10', 'PROVISIONAL_CREDIT_POSTED',
             'A1', 'Provisional credit $250.00'),
            ('E1', 'HL-2025-000001', '2025-03-03', 'CLAIM_OPENED',
             'A1', 'Received by phone');
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(tools, "CASE_DB", str(path))
    return path


def _blocks(out: str) -> dict[str, str]:
    """Split the output into {title: body} by its blank-line separated blocks."""
    blocks = {}
    for block in out.split("\n\n"):
        title, _, body = block.partition("\n")
        blocks[title] = body
    return blocks


def test_model_sees_only_case_id():
    assert set(get_case.args) == {"case_id"}


def test_tool_has_a_description():
    assert get_case.description.strip()
    assert "case" in get_case.description


def test_three_blocks_in_order(case_db):
    out = get_case.invoke({"case_id": "HL-2025-000001"})
    assert list(_blocks(out)) == ["Case", "Disputed transaction", "Events"]


def test_case_block_has_the_fields(case_db):
    case = _blocks(get_case.invoke({"case_id": "HL-2025-000001"}))["Case"]
    assert "case_id=HL-2025-000001" in case
    assert "notice_date=2025-03-03" in case


def test_empty_fields_are_shown_as_none(case_db):
    # "no reversal" is a fact the model needs, so the field is not dropped
    case = _blocks(get_case.invoke({"case_id": "HL-2025-000001"}))["Case"]
    assert "reversal_date=None" in case


def test_transaction_block_shows_the_real_channel(case_db):
    # the case says "Electronic fund transfer"; the transaction says WIRE
    txn = _blocks(get_case.invoke({"case_id": "HL-2025-000001"}))[
        "Disputed transaction"
    ]
    assert "txn_id=T1" in txn
    assert "channel=WIRE" in txn


def test_events_one_line_each_oldest_first(case_db):
    events = _blocks(get_case.invoke({"case_id": "HL-2025-000001"}))["Events"]
    assert events.splitlines() == [
        "2025-03-03 CLAIM_OPENED: Received by phone",
        "2025-03-10 PROVISIONAL_CREDIT_POSTED: Provisional credit $250.00",
    ]


def test_output_does_not_end_with_a_newline(case_db):
    assert not get_case.invoke({"case_id": "HL-2025-000001"}).endswith("\n")


def test_unknown_case_returns_a_message(case_db):
    out = get_case.invoke({"case_id": "HL-0000-000000"})
    assert out == "No case HL-0000-000000 in the case database"


def test_missing_transaction_and_no_events_are_said(case_db):
    out = get_case.invoke({"case_id": "HL-2025-000002"})
    assert "Disputed transaction T-MISSING not found" in out
    assert "Events not found for case HL-2025-000002" in out


def test_does_not_change_the_case_db(case_db):
    before = case_db.read_bytes()
    get_case.invoke({"case_id": "HL-2025-000001"})
    get_case.invoke({"case_id": "HL-0000-000000"})
    assert case_db.read_bytes() == before


def test_opens_read_only(tmp_path, monkeypatch):
    # a read-write connect would create an empty DB at a wrong path;
    # read-only fails instead
    missing = tmp_path / "no_such.sqlite"
    monkeypatch.setattr(tools, "CASE_DB", str(missing))
    with pytest.raises(sqlite3.OperationalError):
        get_case.invoke({"case_id": "HL-2025-000001"})
    assert not missing.exists()


real = pytest.mark.skipif(not REAL_CASE_DB.exists(), reason="no case DB")


@real
def test_real_case_with_its_atm_transaction_and_seven_events():
    blocks = _blocks(get_case.invoke({"case_id": "HL-2021-005253"}))
    assert "coverage_note=Electronic fund transfer" in blocks["Case"]
    assert "channel=ATM" in blocks["Disputed transaction"]
    events = blocks["Events"].splitlines()
    assert len(events) == 7
    assert events[0].startswith("2021-01-12 CLAIM_OPENED")
    assert events[-1].startswith("2021-02-25 NOTICE_SENT")
