from datetime import date

from policypilot.ingest.normalize import parse_date, parse_version, pick_valid_from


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
