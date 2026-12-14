"""Business-day and calendar-day arithmetic for dispute deadlines.

Convention (CPS-SOP-231, checked against the answer key): a business day is
Monday to Friday, excluding the listed holidays. The start date is day 0; the
count covers the days after it, up to and including the end date. Pure
functions: the caller passes the holidays (the agent tools load them from the
case DB).
"""

from datetime import date, datetime, timedelta

import numpy as np


def count_days(start: str, end: str, holidays: set[date], business: bool = True) -> int:
    """Days from start to end: business days (default) or calendar days.

    Raises ValueError for a date not in YYYY-MM-DD form or an end before the
    start. numpy counts [start, end), so both dates move one day forward to
    count (start, end].
    """
    start_date = parse_date(start)
    end_date = parse_date(end)
    if not start_date:
        raise ValueError("start date must be in YYYY-MM-DD format")
    if not end_date:
        raise ValueError("end date must be in YYYY-MM-DD format")

    if end_date < start_date:
        raise ValueError("end date must be on or after start date")
    if business:
        one_day = timedelta(days=1)
        return int(
            np.busday_count(
                start_date + one_day, end_date + one_day, holidays=list(holidays)
            )
        )
    else:
        return (end_date - start_date).days


def add_days(start: str, n: int, holidays: set[date], business: bool = True) -> date:
    """The date n business days (default) or n calendar days after start.

    Raises ValueError for a date not in YYYY-MM-DD form or a negative n.
    roll="backward" keeps start as day 0 when it is a weekend or holiday, so
    count_days(start, add_days(start, n)) == n.
    """
    start_date = parse_date(start)
    if not start_date:
        raise ValueError("start date must be in YYYY-MM-DD format")
    if n < 0:
        raise ValueError("days cannot be less than 0")
    if n == 0:
        return start_date
    if business:
        return np.busday_offset(
            start_date, n, roll="backward", holidays=list(holidays)
        ).astype(date)
    else:
        return start_date + timedelta(days=n)


def parse_date(s: str) -> date | None:
    """The date for a strict YYYY-MM-DD string, else None.

    strptime rejects 20210111 and week dates; fromisoformat rejects 2021-1-11;
    together only the zero-padded form passes.
    """
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return date.fromisoformat(s)
    except ValueError:
        return None
