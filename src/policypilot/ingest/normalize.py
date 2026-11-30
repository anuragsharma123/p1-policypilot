import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime

DATE_FORMATS = ["%Y-%m-%d", "%B %d, %Y"]

VERSION_FORMAT = re.compile(r"^(\d+)(?:\.0)?$")


# parse date from multiple format, email to be handled differently using email tools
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


# parse version to return whole number as we dnt support float format anywhere.
def parse_version(raw: str) -> int | None:
    matched = VERSION_FORMAT.match(raw.strip())
    if matched:
        return int(matched.group(1))
    return None
