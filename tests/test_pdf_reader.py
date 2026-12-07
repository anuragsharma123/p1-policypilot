from collections import Counter
from pathlib import Path

import pytest

from policypilot.reader.pdf_reader import join_wrapped, read_body, read_header

BASE_POLICY_PORTAL = "data/corpus/policy-portal"
BASE_POLICY = "data/corpus/policy-portal/Policies"
BASE_CONSUMER_AGREEMENT = (
    "data/corpus/policy-portal/Customer Agreements and Disclosures"
)


def test_read_header_docid():
    h = read_header(
        Path(
            f"{BASE_POLICY}/POL-001 Consumer Error Resolution Policy (Electronic Fund Transfers and Card Disputes) v4.pdf"
        )
    )
    assert h["Document ID"] == "POL-001"


def test_read_header_version():
    h = read_header(
        Path(
            f"{BASE_POLICY}/POL-001 Consumer Error Resolution Policy (Electronic Fund Transfers and Card Disputes) v4.pdf"
        )
    )
    assert h["Version"] == "4"


def test_read_header_Owner():
    h = read_header(
        Path(
            f"{BASE_POLICY}/POL-001 Consumer Error Resolution Policy (Electronic Fund Transfers and Card Disputes) v4.pdf"
        )
    )
    assert h["Owner"] == "Dana Whitfield"


def test_scanned_pdf_none_case():
    h = read_header(
        Path(
            f"{BASE_POLICY_PORTAL}/Assurance Reports/2018/CT-2018-01 Compliance Testing- Reg E Notices of Error.pdf"
        )
    )
    assert h is None


def test_date_table_row():
    h = read_header(
        Path(
            f"{BASE_POLICY}/POL-001 Consumer Error Resolution Policy (Electronic Fund Transfers and Card Disputes) v4.pdf"
        )
    )
    assert h["Effective Date"] == "2025-01-15"
    assert h["Issue Date"] == "2025-01-15"


def test_date_key_line():
    h = read_header(
        Path(
            f"{BASE_CONSUMER_AGREEMENT}/TERMS-DEBIT Harborline Debit Mastercard Terms and Conditions (2023-06-05).pdf"
        )
    )
    assert h["Effective Date"] == "June 5, 2023"


def test_date_sentence():
    h = read_header(
        Path(
            f"{BASE_CONSUMER_AGREEMENT}/TERMS-DAA Deposit Account Agreement (2025-01-01).pdf"
        )
    )

    assert h["Effective Date"] == "January 1, 2025"


# --- read_body ---

CT_2022_02 = f"{BASE_POLICY_PORTAL}/Assurance Reports/2022/CT-2022-02 Compliance Testing- Provisional Credit Reversals.pdf"
IA_2021_07_SCANNED = f"{BASE_POLICY_PORTAL}/Assurance Reports/2021/IA-2021-07 Internal Audit- Regulation E Error Resolution — Provisional Credit Timeliness.pdf"


@pytest.fixture(scope="module")
def ct_2022_02_body():
    return read_body(Path(CT_2022_02))


def test_join_wrapped():
    # a trailing space means the line wraps on to the next one
    lines = ["Title Compliance Testing: Provisional Credit ", "Reversals", "Version 1"]
    assert join_wrapped(lines) == [
        "Title Compliance Testing: Provisional Credit Reversals",
        "Version 1",
    ]


def test_join_wrapped_last_line_open():
    assert join_wrapped(["ends with a space "]) == ["ends with a space"]


def test_body_skips_running_header(ct_2022_02_body):
    # the 2 running-header lines at the top of every page are dropped
    assert ct_2022_02_body[0].text == "Harborline Bank, N.A."
    assert not any("Uncontrolled when printed" in b.text for b in ct_2022_02_body)
    assert not any("Internal Use Only" in b.text for b in ct_2022_02_body)


def test_body_wrapped_line_joined(ct_2022_02_body):
    texts = [b.text for b in ct_2022_02_body]
    assert "Title Compliance Testing: Provisional Credit Reversals" in texts


def test_body_bullets_are_list_items(ct_2022_02_body):
    items = [b.text for b in ct_2022_02_body if b.kind == "list_item"]
    assert any(
        t.startswith("F-1 (Medium): In a portion of sampled cases") for t in items
    )
    assert not any("\uf0b7" in b.text for b in ct_2022_02_body)


def test_body_no_empty_or_padded_blocks(ct_2022_02_body):
    assert all(b.text and b.text == b.text.strip() for b in ct_2022_02_body)


def test_body_scanned_pdf_is_empty():
    assert read_body(Path(IA_2021_07_SCANNED)) == []


def test_body_all_corpus_pdf():
    counts = Counter()
    empty = 0
    for f in sorted(Path("data/corpus").rglob("*.pdf")):
        blocks = read_body(f)
        if not blocks:
            empty += 1
        for b in blocks:
            counts[(b.kind, b.level)] += 1
    assert empty == 7  # scanned, no text layer
    assert counts == {("list_item", 0): 3153, ("para", 0): 9978}
