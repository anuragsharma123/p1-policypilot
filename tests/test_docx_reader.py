from collections import Counter
from pathlib import Path

import pytest

from policypilot.reader.docx_reader import _parse_key_line, read_body, read_header

BASE_SHAREPOINT = "data/corpus/sharepoint"
BASE_DISPUTE_OPS = f"{BASE_SHAREPOINT}/Disputes Ops Library"
BASE_CONSUMER_COMPLIANCE = f"{BASE_SHAREPOINT}/Consumer Compliance Committee"


def test_dop_211_v2_header():
    h = read_header(
        Path(
            f"{BASE_DISPUTE_OPS}/Procedures/Archive (do not use)/DOP-211 Provisional Credit v2.docx"
        )
    )
    assert h["Document ID"] == "DOP-211"


def test_minutes_2019_02():
    h = read_header(
        Path(f"{BASE_CONSUMER_COMPLIANCE}/Minutes/2019/CCC-MIN-2019-02.docx")
    )
    assert h["Version"] == "1"


def test_memo_subject_keeps_second_colon():
    path = f"{BASE_DISPUTE_OPS}/Memos and Bulletins/2018/MEMO-2018-05 Reminder- oral notices start the clock.docx"
    h = read_header(Path(path))
    assert h["Subject"] == "Reminder: oral notices start the clock"


def test_document_more_than_id():
    path = f"{BASE_DISPUTE_OPS}/Procedures/Archive (do not use)/DOP-211 Provisional Credit v2.docx"
    h = read_header(Path(path))
    assert h["Version"] == "2.0"


def test_memo_table_not_with_doc_id():
    path = f"{BASE_DISPUTE_OPS}/Memos and Bulletins/2019/MEMO-2019-04 FlexCard disputes now in scope.docx"
    h = read_header(Path(path))
    assert h["Memo ID"] == "MEMO-2019-04"


def test_title_must_not_be_key():
    path = f"{BASE_DISPUTE_OPS}/Scripts and Letters/Letter Templates/LTR-03 Provisional Credit Notice.docx"
    h = read_header(Path(path))
    assert "LTR-03 — Letter Template" not in h
    assert h["Version"] == "2"


def test_dont_read_body():
    path = f"{BASE_CONSUMER_COMPLIANCE}/Minutes/2023/CCC-MIN-2023-03.docx"
    h = read_header(Path(path))
    assert "Meeting date" not in h


def test_fake_header():
    path = f"{BASE_DISPUTE_OPS}/Scripts and Letters/Letter Templates/_Versions/LTR-04 Final Determination — Error Found v1.docx"
    h = read_header(Path(path))
    assert h is None


def test_parse_key_line():
    assert _parse_key_line("Version: 2") == ("Version", "2")
    assert _parse_key_line("Purpose") is None


# --- read_body ---

SOP_228 = (
    f"{BASE_DISPUTE_OPS}/Procedures/CPS-SOP-228 Escalating Disputes to Complaints.docx"
)


@pytest.fixture(scope="module")
def sop_228_body():
    return read_body(Path(SOP_228))


def test_body_first_block_is_title(sop_228_body):
    first = sop_228_body[0]
    assert first.kind == "heading"
    assert first.level == 1
    assert first.text == "CPS-SOP-228 — Escalating Disputes to Complaints"


def test_body_heading_levels(sop_228_body):
    headings = [(b.text, b.level) for b in sop_228_body if b.kind == "heading"]
    assert ("1 Purpose", 2) in headings
    assert ("2.1 In Scope", 3) in headings


def test_body_list_items(sop_228_body):
    assert any(
        b.kind == "list_item" and b.text == "ATM disputes;" for b in sop_228_body
    )


def test_body_no_empty_blocks(sop_228_body):
    assert all(b.text.strip() for b in sop_228_body)


def test_body_table_row_format(sop_228_body):
    rows = [b.text for b in sop_228_body if b.kind == "table_row"]
    assert rows[1] == "| Document ID | CPS-SOP-228 |"
    assert "| Credit Card Investigations | CMP-CREDITCARD | Assigned analyst |" in rows


def test_body_keeps_document_order(sop_228_body):
    # the control table sits between the "Document Control" and "1 Purpose" headings
    texts = [b.text for b in sop_228_body]
    control = texts.index("Document Control")
    purpose = texts.index("1 Purpose")
    assert texts[control + 1] == "| Field | Value |"
    assert all(b.kind == "table_row" for b in sop_228_body[control + 1 : purpose])


def test_body_all_corpus_docx():
    counts = Counter()
    for f in sorted(Path("data/corpus").rglob("*.docx")):
        blocks = read_body(f)
        assert sum(1 for b in blocks if b.kind == "heading" and b.level == 1) == 1
        for b in blocks:
            counts[(b.kind, b.level)] += 1
    assert counts == {
        ("heading", 1): 159,
        ("heading", 2): 1429,
        ("heading", 3): 1377,
        ("heading", 4): 1414,
        ("list_item", 0): 10250,
        ("para", 0): 4942,
        ("table_row", 0): 7627,
    }
