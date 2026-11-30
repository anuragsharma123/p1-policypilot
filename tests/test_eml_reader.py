from pathlib import Path

from policypilot.reader.eml_reader import read_header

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
