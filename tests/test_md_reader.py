from collections import Counter
from pathlib import Path

import pytest

from policypilot.reader.md_reader import read_body, read_header

BASE_REGULATION = "data/real/regulations"


def test_read_header_regulation():
    h = read_header(Path(f"{BASE_REGULATION}/reg-e/1005.11/2017-01-01.md"))
    assert h["regulation"] == "reg-e"


def test_read_header_effective_date():
    h = read_header(Path(f"{BASE_REGULATION}/reg-e/1005.11/2017-01-01.md"))
    assert h["version_effective_date"] == "2017-01-01"


def test_read_header_next_effective_date():
    h = read_header(Path(f"{BASE_REGULATION}/reg-e/1005.11/2017-01-01.md"))
    assert h["next_version_date"] == "2017-04-25"


def test_read_header_next_for_null():
    h = read_header(Path(f"{BASE_REGULATION}/reg-e/1005.1/2017-01-01.md"))
    assert h["next_version_date"] == "null"


@pytest.fixture(scope="module")
def reg_e_body():
    return read_body(Path(f"{BASE_REGULATION}/reg-e/1005.11/2017-01-01.md"))


def test_read_body_first_block_is_title_heading(reg_e_body):
    assert reg_e_body[0].kind == "heading"
    assert reg_e_body[0].level == 1
    assert reg_e_body[0].text == "§ 1005.11 Procedures for resolving errors."


def test_read_body_skips_front_matter(reg_e_body):
    assert not any("source_url" in b.text for b in reg_e_body)


def test_read_body_skips_amendment_notes(reg_e_body):
    assert not any(b.text.startswith(">") for b in reg_e_body)


def test_read_body_keeps_text_unchanged(reg_e_body):
    para = next(b for b in reg_e_body if b.text.startswith("(a)"))
    assert para.kind == "para"
    assert para.level == 0
    assert para.text.startswith("(a) *Definition of error* - (1)")


def test_read_body_known_quote_in_one_block(reg_e_body):
    quote = (
        "(ii) An incorrect electronic fund transfer to or from the consumer's account;"
    )
    assert any(b.text == quote for b in reg_e_body)


def test_read_body_heading_levels():
    body = read_body(Path(f"{BASE_REGULATION}/reg-z/1026.13/2017-01-01.md"))
    levels = Counter(b.level for b in body if b.kind == "heading")
    assert set(levels) <= {1, 2, 3, 4}
    assert levels[1] == 1


def test_read_body_all_regulations():
    counts = Counter()
    for f in Path(BASE_REGULATION).rglob("*.md"):
        for b in read_body(f):
            counts[(b.kind, b.level)] += 1
    assert counts == {
        ("para", 0): 11448,
        ("heading", 1): 125,
        ("heading", 2): 230,
        ("heading", 3): 1466,
        ("heading", 4): 583,
    }
