from datetime import date
from pathlib import Path

from policypilot.ingest.normalize import (
    make_doc_id,
    normalize,
    parse_date,
    parse_version,
    pick_valid_from,
)
from policypilot.model import FileRecord


def _record(path: str, header: dict[str, str] | None) -> FileRecord:
    return FileRecord(
        root=Path("data/corpus"),
        path=Path(path),
        sha256="x",
        source_system="test",
        is_official=True,
        header=header,
    )


SOP_RECORD = _record(
    "sharepoint/Disputes Ops Library/Procedures/_Versions/CPS-SOP-211 Provisional Credit v1.docx",
    {"Document ID": "CPS-SOP-211", "Version": "1.0"},
)

MEMO_RECORD = _record(
    "sharepoint/Disputes Ops Library/Memos and Bulletins/2018/MEMO-2018-05.docx",
    {"Memo ID": "MEMO-2018-05", "Subject": "Reminder: oral notices start the clock"},
)

REG_RECORD = FileRecord(
    root=Path("data/real"),
    path=Path("regulations/reg-e/1005.11/2017-01-01.md"),
    sha256="x",
    source_system="eCFR",
    is_official=True,
    header={"regulation": "reg-e", "section": "1005.11"},
)

NO_ID_RECORD = _record(
    "sharepoint/Disputes Ops Library/Scripts and Letters/LTR-03.docx",
    {"Version": "2"},
)

FULL_SOP_RECORD = _record(
    "sharepoint/Disputes Ops Library/Procedures/_Versions/CPS-SOP-211 Provisional Credit v1.docx",
    {
        "Document ID": "CPS-SOP-211",
        "Title": "Provisional Credit",
        "Version": "1.0",
        "Effective Date": "2023-06-05",
        "Owner": "Luis Carvajal",
        "Replaces": "DOP-211",
    },
)


def test_date_parsing_iso():
    t = parse_date("2025-01-15")
    assert t == date(2025, 1, 15)


def test_date_parsing_long_date():
    t = parse_date("January 1, 2025")
    assert t == date(2025, 1, 1)


def test_date_parsing_email_date():
    t = parse_date("Mon, 09 Jul 2018 04:18:00 -0000")
    assert t == date(2018, 7, 9)


def test_date_parsing_null_date():
    t = parse_date("null")
    assert t is None


def test_date_parsing_non_date():
    t = parse_date("Active")
    assert t is None


def test_version_parsing_int():
    t = parse_version("1")
    assert t == 1
    t = parse_version("2")
    assert t == 2


def test_version_parsing_int_zero_format():
    t = parse_version("1.0")
    assert t == 1
    t = parse_version("2.0")
    assert t == 2


def test_version_parsing_pure_float():
    t = parse_version("2.5")
    assert t is None


def test_version_parsing_non_int():
    t = parse_version("v2")
    assert t is None


def test_version_parsing_empty():
    t = parse_version("")
    assert t is None


def test_pick_date_effective():
    t = pick_valid_from({"Effective Date": "2025-01-15", "Issue Date": "2025-01-20"})
    assert t == date(2025, 1, 15)


def test_pick_date_issue():
    t = pick_valid_from({"Issue date": "2024-02-16"})
    assert t == date(2024, 2, 16)


def test_pick_date_status_ignored():
    t = pick_valid_from(
        {"Status at issue": "Active", "Effective / issued": "2017-04-01"}
    )
    assert t == date(2017, 4, 1)


def test_pick_date_update_ignored():
    t = pick_valid_from({"Last updated": "2023-06-05"})
    assert t is None


def test_pick_date_missing_date():
    t = pick_valid_from({"Meeting Date": "2019-02-14"})
    assert t == date(2019, 2, 14)


def test_pick_date_email_date():
    t = pick_valid_from({"Date": "Mon, 09 Jul 2018 04:18:00 -0000"})
    assert t == date(2018, 7, 9)


def test_sop_doc_id():
    t = make_doc_id(SOP_RECORD)
    assert t == "CPS-SOP-211"


def test_memo_doc_id():
    t = make_doc_id(MEMO_RECORD)
    assert t == "MEMO-2018-05"


def test_reg_doc_id():
    t = make_doc_id(REG_RECORD)
    assert t == "REG-E-1005.11"


def test_no_doc_id():
    t = make_doc_id(NO_ID_RECORD)
    assert t is None


def test_normalize_full_header():
    n = normalize(FULL_SOP_RECORD)
    assert n.file is FULL_SOP_RECORD
    assert n.doc_id == "CPS-SOP-211"
    assert n.version == 1
    assert n.valid_from == date(2023, 6, 5)
    assert n.owner == "Luis Carvajal"
    assert n.title == "Provisional Credit"
    assert n.replaces == "DOP-211"


def test_normalize_memo_title_from_subject():
    n = normalize(MEMO_RECORD)
    assert n.doc_id == "MEMO-2018-05"
    assert n.title == "Reminder: oral notices start the clock"
    assert n.version is None


def test_normalize_regulation():
    n = normalize(REG_RECORD)
    assert n.doc_id == "REG-E-1005.11"
    assert n.version is None


def test_normalize_no_header():
    n = normalize(_record("shared-drive/S_CPS_Disputes/tracker.xlsx", None))
    assert n.doc_id is None
    assert n.version is None
    assert n.valid_from is None
    assert n.owner is None
    assert n.title is None
    assert n.replaces is None
