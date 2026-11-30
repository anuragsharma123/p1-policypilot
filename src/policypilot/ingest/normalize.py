import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime

from policypilot.model import FileRecord, NormalizedRecord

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


def pick_valid_from(header: dict[str, str]) -> date | None:
    date_priority_order: list[tuple[int, str]] = []
    for key, value in header.items():
        # date returns None if not of matching date header key
        priority = _date_priority(key)
        if priority is not None:
            date_priority_order.append((priority, value))
    if date_priority_order:
        _, value = min(date_priority_order)
        return parse_date(value)
    return None


def _date_priority(label: str) -> int | None:
    key = label.lower().replace(" ", "")
    match key:
        case s if (
            s.startswith(("effective", "edition")) or s == "version_effective_date"
        ):
            return 1
        case s if s.startswith("issue"):
            return 2
        case s if s.startswith("meetingdate"):
            return 3
        case s if s == "date":
            return 4
        case _:
            return None


def make_doc_id(record: FileRecord) -> str | None:
    if record.header and "Document ID" in record.header:
        return record.header["Document ID"]
    elif record.header and "Memo ID" in record.header:
        return record.header["Memo ID"]
    elif record.source_system == "eCFR" and record.path.suffix.lower() == ".md":
        path_break = record.path.parts
        if len(path_break) >= 4:
            return f"{path_break[1].upper()}-{path_break[2].upper()}"
    return None


def normalize(record: FileRecord) -> NormalizedRecord:

    header = record.header or {}
    version = None
    if "Version" in header:
        version = parse_version(header["Version"])
    normalize_record = NormalizedRecord(
        file=record,
        doc_id=make_doc_id(record),
        version=version,
        valid_from=pick_valid_from(header),
        owner=header.get("Owner"),
        title=header.get("Title") or header.get("title") or header.get("Subject"),
        replaces=header.get("Replaces"),
    )
    return normalize_record
