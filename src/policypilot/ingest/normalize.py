from datetime import date, datetime
from email.utils import parsedate_to_datetime

DATE_FORMATS = ["%Y-%m-%d", "%B %d, %Y"]


def parse_date(raw: str) -> date | None:
    for frmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, frmt).date()
        except ValueError:
            continue
    # if the raw string is in email format
    try:
        return parsedate_to_datetime(raw).date()
    except ValueError:
        return None
