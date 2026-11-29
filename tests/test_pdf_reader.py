from pathlib import Path

from policypilot.reader.pdf_reader import read_header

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
