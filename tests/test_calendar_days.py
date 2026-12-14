"""calendar_days (pure functions) and the count_days / add_days agent tools.

Expected values come from the answer key (Q094, Q097, Q098 and the
deadline_calc questions) and the 2021 / 2026 calendars.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest

from policypilot.agent import tools
from policypilot.calendar_days import add_days, count_days, parse_date

MLK_2021 = {date(2021, 1, 18)}
REAL_CASE_DB = Path("data/db/harborline_disputes.sqlite")


# parse_date


@pytest.mark.parametrize("s", ["2021-01-11", "2024-02-29"])
def test_parse_date_accepts_yyyy_mm_dd(s):
    assert parse_date(s) == date.fromisoformat(s)


@pytest.mark.parametrize(
    "s", ["20210111", "2021-W02-1", "2021-1-11", "11/01/2021", "2021-02-30", "", "x"]
)
def test_parse_date_rejects_other_forms(s):
    assert parse_date(s) is None


# count_days


@pytest.mark.parametrize(
    "start, end, expected",
    [
        ("2021-01-11", "2021-01-19", 5),  # Q098
        ("2021-01-12", "2021-02-01", 13),  # Q094
        ("2021-01-11", "2021-01-22", 8),  # Q097
    ],
)
def test_count_business_days_matches_the_answer_key(start, end, expected):
    assert count_days(start, end, MLK_2021) == expected


def test_start_is_day_0_and_end_is_counted():
    # Mon -> Sat: Tue..Fri count, Sat is a weekend (numpy alone gives 5)
    assert count_days("2021-01-11", "2021-01-16", MLK_2021) == 4
    # Sat -> Tue: Mon is MLK Day, so only Tue counts
    assert count_days("2021-01-16", "2021-01-19", MLK_2021) == 1


def test_end_on_a_holiday_is_not_counted():
    assert count_days("2021-01-15", "2021-01-18", MLK_2021) == 0


def test_same_day_is_zero():
    assert count_days("2021-01-11", "2021-01-11", MLK_2021) == 0


def test_calendar_days_ignore_weekends_and_holidays():
    assert count_days("2026-09-25", "2026-11-25", set(), business=False) == 61
    assert count_days("2021-01-11", "2021-01-19", MLK_2021, business=False) == 8


def test_holidays_outside_the_range_are_ignored():
    many = MLK_2021 | {date(2020, 12, 25), date(2021, 7, 5)}
    assert count_days("2021-01-11", "2021-01-19", many) == 5


def test_count_rejects_bad_dates_and_reversed_ranges():
    with pytest.raises(ValueError, match="start date"):
        count_days("2021-1-11", "2021-01-19", MLK_2021)
    with pytest.raises(ValueError, match="end date must be in"):
        count_days("2021-01-11", "bad", MLK_2021)
    with pytest.raises(ValueError, match="on or after"):
        count_days("2021-01-19", "2021-01-11", MLK_2021)


# add_days


@pytest.mark.parametrize(
    "start, n, holiday, expected",
    [
        ("2026-11-25", 10, date(2026, 11, 26), date(2026, 12, 10)),  # Thanksgiving
        ("2026-06-15", 10, date(2026, 6, 19), date(2026, 6, 30)),  # Juneteenth
        ("2026-10-07", 10, date(2026, 10, 12), date(2026, 10, 22)),  # Columbus Day
        ("2026-12-18", 5, date(2026, 12, 25), date(2026, 12, 28)),  # Christmas
    ],
)
def test_add_business_days_matches_the_answer_key(start, n, holiday, expected):
    assert add_days(start, n, {holiday}) == expected


def test_add_calendar_days():
    assert add_days("2026-10-05", 90, set(), business=False) == date(2027, 1, 3)


def test_add_days_returns_a_python_date():
    assert type(add_days("2026-11-25", 10, set())) is date


def test_add_zero_days_is_the_start_even_on_a_weekend_or_holiday():
    assert add_days("2026-11-28", 0, set()) == date(2026, 11, 28)  # Saturday
    thanksgiving = {date(2026, 11, 26)}
    assert add_days("2026-11-26", 0, thanksgiving) == date(2026, 11, 26)


def test_add_from_a_weekend_start_counts_the_next_business_day_as_1():
    assert add_days("2026-11-28", 1, set()) == date(2026, 11, 30)  # Sat -> Mon


def test_add_and_count_agree():
    holidays = {date(2026, 11, 26), date(2026, 12, 25)}
    for offset in range(45):
        start = (date(2026, 11, 1) + timedelta(days=offset)).isoformat()
        for n in range(15):
            end = add_days(start, n, holidays).isoformat()
            assert count_days(start, end, holidays) == n, (start, n)


def test_add_rejects_bad_dates_and_negative_days():
    with pytest.raises(ValueError, match="start date"):
        add_days("20261125", 3, set())
    with pytest.raises(ValueError, match="0"):
        add_days("2026-11-25", -1, set())


# tools (holidays from a small case DB)


@pytest.fixture
def holiday_db(tmp_path, monkeypatch):
    """Case DB with three years of holidays: 2020-2022."""
    import sqlite3

    path = tmp_path / "cases.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE holidays (date DATE, name TEXT)")
    conn.executemany(
        "INSERT INTO holidays VALUES (?, ?)",
        [
            ("2020-12-25", "Christmas Day"),
            ("2021-01-18", "Martin Luther King Jr. Day"),
            ("2022-01-17", "Martin Luther King Jr. Day"),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(tools, "CASE_DB", str(path))
    tools.fetch_holidays.cache_clear()
    yield path
    tools.fetch_holidays.cache_clear()


def test_tools_show_the_model_only_dates_and_the_flag():
    assert set(tools.count_days.args) == {"start", "end", "business"}
    assert set(tools.add_days.args) == {"start", "days", "business"}
    assert tools.count_days.description.strip()
    assert tools.add_days.description.strip()


def test_fetch_holidays_loads_dates_and_names(holiday_db):
    assert tools.fetch_holidays() == {
        date(2020, 12, 25): "Christmas Day",
        date(2021, 1, 18): "Martin Luther King Jr. Day",
        date(2022, 1, 17): "Martin Luther King Jr. Day",
    }


def test_count_tool_uses_the_db_holidays(holiday_db):
    out = tools.count_days.invoke({"start": "2021-01-12", "end": "2021-02-01"})
    assert out == "13 business days from 2021-01-12 to 2021-02-01"


def test_count_tool_says_calendar_days(holiday_db):
    out = tools.count_days.invoke(
        {"start": "2021-01-11", "end": "2021-01-19", "business": False}
    )
    assert out == "8 calendar days from 2021-01-11 to 2021-01-19"


def test_count_tool_refuses_years_without_a_calendar(holiday_db):
    out = tools.count_days.invoke({"start": "2019-12-20", "end": "2020-01-05"})
    assert out.startswith("No holiday calendar for 2019")


def test_calendar_days_need_no_holiday_calendar(holiday_db):
    out = tools.count_days.invoke(
        {"start": "2030-01-01", "end": "2030-04-01", "business": False}
    )
    assert out == "90 calendar days from 2030-01-01 to 2030-04-01"


def test_count_tool_returns_errors_as_text(holiday_db):
    out = tools.count_days.invoke({"start": "2021-02-01", "end": "2021-01-12"})
    assert out == "Error: end date must be on or after start date"
    out = tools.count_days.invoke({"start": "bad", "end": "2021-01-12"})
    assert out.startswith("Error: start date")


def test_add_tool_gives_the_date_and_weekday(holiday_db):
    out = tools.add_days.invoke({"start": "2021-01-11", "days": 5})
    assert out == "2021-01-19 (Tuesday) is 5 business days after 2021-01-11"


def test_add_tool_says_calendar_days(holiday_db):
    out = tools.add_days.invoke({"start": "2021-01-11", "days": 5, "business": False})
    assert out == "2021-01-16 (Saturday) is 5 calendar days after 2021-01-11"


def test_add_tool_refuses_a_result_past_the_calendar(holiday_db):
    out = tools.add_days.invoke({"start": "2022-12-20", "days": 10})
    assert out == "No holiday calendar for 2023 (covers 2016-2027)"


def test_add_tool_refuses_a_start_before_the_calendar(holiday_db):
    out = tools.add_days.invoke({"start": "2019-06-03", "days": 5})
    assert out.startswith("No holiday calendar for 2019")


def test_add_tool_returns_errors_as_text(holiday_db):
    out = tools.add_days.invoke({"start": "2021-01-11", "days": -1})
    assert out == "Error: days cannot be less than 0"


@pytest.mark.skipif(not REAL_CASE_DB.exists(), reason="no case DB")
def test_real_holidays_cover_2016_to_2027():
    tools.fetch_holidays.cache_clear()
    holidays = tools.fetch_holidays()
    assert len(holidays) == 145
    assert {d.year for d in holidays} == set(range(2016, 2028))
    assert holidays[date(2026, 11, 26)] == "Thanksgiving Day"
