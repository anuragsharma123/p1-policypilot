from pathlib import Path

from policypilot.reader.html_reader import read_header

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
