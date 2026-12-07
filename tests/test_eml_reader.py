from pathlib import Path

import pytest

from policypilot.reader.eml_reader import read_body, read_header

BASE_EML = "data/corpus/email"


def test_read_header_doc_id():
    h = read_header(
        Path(
            f"{BASE_EML}/2018-07/EML-001 Question on oral notices from Grand Rapids team.eml"
        )
    )
    assert h["Document ID"] == "EML-001"


def test_read_header_date():
    h = read_header(
        Path(
            f"{BASE_EML}/2018-07/EML-001 Question on oral notices from Grand Rapids team.eml"
        )
    )
    assert h["Date"] == "Mon, 09 Jul 2018 04:18:00 -0000"


# --- read_body ---

EML_001 = (
    f"{BASE_EML}/2018-07/EML-001 Question on oral notices from Grand Rapids team.eml"
)


@pytest.fixture(scope="module")
def eml_001_body():
    return read_body(Path(EML_001))


def test_body_first_block_is_message_header(eml_001_body):
    first = eml_001_body[0]
    assert first.kind == "para"
    assert first.text.startswith(
        "From: Tasha Morrow To: Gregory Hale; Luis Carvajal Cc:"
    )


def test_body_keeps_every_message_in_thread(eml_001_body):
    senders = [
        b.text.split(" To:")[0] for b in eml_001_body if b.text.startswith("From: ")
    ]
    assert senders[:3] == [
        "From: Tasha Morrow",
        "From: Gregory Hale",
        "From: Luis Carvajal",
    ]


def test_body_paragraph_text(eml_001_body):
    texts = [b.text for b in eml_001_body]
    assert "Greg," in texts
    assert "Thanks. I’m seeing the same question come up in the newer classes." in texts


def test_body_single_line_no_separators(eml_001_body):
    for b in eml_001_body:
        assert b.text and "\n" not in b.text and "  " not in b.text
        assert b.text != "---"


def test_body_all_corpus_eml():
    files = sorted(Path("data/corpus").rglob("*.eml"))
    blocks = [b for f in files for b in read_body(f)]
    assert len(files) == 20
    assert len(blocks) == 339
    assert all(b.kind == "para" and b.level == 0 for b in blocks)
