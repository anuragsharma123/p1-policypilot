from pathlib import Path

from policypilot.reader.docx_reader import _parse_key_line, read_header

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
