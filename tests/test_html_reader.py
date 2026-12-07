from collections import Counter
from pathlib import Path

import pytest

from policypilot.reader.html_reader import read_body, read_header

BASE_WIKI = "data/corpus/wiki"


def test_read_header_version():
    h = read_header(
        Path(f"{BASE_WIKI}/OpsWiki/merchant-credit-received-during-investigation.html")
    )
    assert h["Version"] == "2"


def test_read_header_dates():
    h = read_header(
        Path(f"{BASE_WIKI}/OpsWiki/merchant-credit-received-during-investigation.html")
    )
    assert h["Effective/issued date"] == "2023-06-05"


def test_read_header_no_doc_id_from_title():
    h = read_header(
        Path(f"{BASE_WIKI}/OpsWiki/merchant-credit-received-during-investigation.html")
    )
    assert h["Document ID"] == "WI-036"


def test_read_header_no_doc_id_from_key():
    h = read_header(Path(f"{BASE_WIKI}/OpsWiki/disputes-operations-home.html"))
    assert h["Document ID"] == "PAGE-HOME"


# --- read_body ---

JA_121 = "data/corpus/sharepoint/Disputes Ops Library/Reference/Liability Limits Quick Reference (from wiki).html"
CLOSING_ERROR_FOUND = f"{BASE_WIKI}/OpsWiki/closing-a-claim-error-found.html"


@pytest.fixture(scope="module")
def ja_121_body():
    return read_body(Path(JA_121))


@pytest.fixture(scope="module")
def closing_body():
    return read_body(Path(CLOSING_ERROR_FOUND))


def test_body_first_block_is_title(ja_121_body):
    first = ja_121_body[0]
    assert first.kind == "heading"
    assert first.level == 1
    assert first.text == "JA-121 — Liability Limits Quick Reference"


def test_body_heading_level_2(ja_121_body):
    assert any(
        b.kind == "heading" and b.level == 2 and b.text == "Quick answer table"
        for b in ja_121_body
    )


def test_body_table_rows(ja_121_body):
    rows = [b.text for b in ja_121_body if b.kind == "table_row"]
    assert (
        rows[0]
        == "| Product | What the customer is asking about | Liability limit to state |"
    )
    assert all(r.startswith("| ") and r.endswith(" |") for r in rows)


def test_body_li_with_p_not_duplicated(closing_body):
    # <li><p>Open the claim in ClaimTrack 2.0.<br/> From the Claims queue ...</p></li> is kept once, as the p
    hits = [
        b
        for b in closing_body
        if b.text.startswith("Open the claim in ClaimTrack 2.0.")
    ]
    assert len(hits) == 1
    assert hits[0].kind == "para"


def test_body_whitespace_collapsed(closing_body):
    # the <br/> plus indentation inside the p becomes a single space
    hit = next(
        b
        for b in closing_body
        if b.text.startswith("Open the claim in ClaimTrack 2.0.")
    )
    assert hit.text.startswith(
        "Open the claim in ClaimTrack 2.0. From the Claims queue"
    )
    assert all("\n" not in b.text and "  " not in b.text for b in closing_body)


def test_body_all_corpus_html():
    counts = Counter()
    for f in sorted(Path("data/corpus").rglob("*.html")):
        blocks = read_body(f)
        assert sum(1 for b in blocks if b.kind == "heading" and b.level == 1) == 1
        assert all(b.text for b in blocks)
        for b in blocks:
            counts[(b.kind, b.level)] += 1
    assert counts == {
        ("heading", 1): 98,
        ("heading", 2): 489,
        ("heading", 3): 74,
        ("list_item", 0): 2615,
        ("para", 0): 1556,
        ("table_row", 0): 308,
    }
