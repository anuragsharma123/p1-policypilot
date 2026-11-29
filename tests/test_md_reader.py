from pathlib import Path

from policypilot.reader.md_reader import read_header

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
