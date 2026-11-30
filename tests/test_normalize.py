from datetime import date

from policypilot.ingest.normalize import parse_date, parse_version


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
