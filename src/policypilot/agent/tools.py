"""Tools the agent can call.

search_policies: as-of vector search over the chunks of the versions in force
    on the question's date.
get_case: one dispute case from the case database (read-only), with its
    disputed transaction and its events.
count_days / add_days: business or calendar days between dates, with the
    federal holidays from the case database.
"""

import functools
import sqlite3
from datetime import date

from langchain.tools import ToolRuntime, tool

from policypilot.agent.state import QuestionContext
from policypilot.calendar_days import add_days as _add_days
from policypilot.calendar_days import count_days as _count_days
from policypilot.calendar_days import parse_date
from policypilot.search.search import vector_search

CASE_DB = "data/db/harborline_disputes.sqlite"


@tool
def search_policies(
    query: str, runtime: ToolRuntime[QuestionContext], as_of: str | None = None
) -> str:
    """Search policy documents in force on the question's date.

    Returns up to 5 passages. Each starts with a header line naming the
    doc_id, version and heading path to cite; the passage text below it is
    unchanged, so quotes can be copied from it word for word.

    Args:
        query: What to look for, in plain words, e.g. "acknowledge a new
            dispute claim". Rephrase and search again if the results miss.
        as_of: Optional date 'YYYY-MM-DD'. Leave it out to use the question's
            date. Set it only to check another date, e.g. when a rule started
            or whether it applied later.
    """
    date = as_of or runtime.context.as_of
    conn = sqlite3.connect(runtime.context.db_path)
    search_results = vector_search(conn, query, date, k=5)
    conn.close()
    response_text: list[str] = []
    if not search_results:
        return f"No documents in force on {date}"
    for hit in search_results:
        response_text.append(f"{hit.doc_id} v{hit.version} {hit.heading}\n{hit.text}")
    return "\n\n".join(response_text)


@tool
def get_case(case_id: str) -> str:
    """Look up one dispute case by its id, e.g. HL-2021-005253.

    Use it when the question names a case. Returns three blocks:
    - Case: every field of the case, e.g. notice_date, claim_type,
      regulation, amount, provisional_credit_date, determination_date,
      procedure_version. None means no value was recorded.
    - Disputed transaction: the transaction the case disputes. Its channel
      is the real payment type (ATM, POS, ACH, WIRE, ...); trust it over the
      case's coverage_note.
    - Events: one line per event, oldest first: date, type, detail.

    The case data has no as-of date; the deadlines that apply come from the
    policies (search_policies) in force on the case's dates.

    Args:
        case_id: The case id as written in the question, e.g. "HL-2021-005253".
    """
    conn = sqlite3.connect(f"file:{CASE_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    case_detail = conn.execute(
        "SELECT * FROM dispute_cases WHERE case_id = ?", (case_id,)
    ).fetchone()
    if case_detail is None:
        conn.close()
        return f"No case {case_id} in the case database"
    case_transaction_details = conn.execute(
        "SELECT * FROM transactions WHERE txn_id = ?", (case_detail["txn_id"],)
    ).fetchall()
    case_events = conn.execute(
        "SELECT event_date, event_type, detail FROM case_events WHERE case_id = ? ORDER BY event_date",
        (case_id,),
    ).fetchall()
    conn.close()

    response_text: list[str] = []
    response_text.append(
        "Case\n" + ", ".join(f"{k}={v}" for k, v in dict(case_detail).items())
    )

    if not case_transaction_details:
        response_text.append(f"Disputed transaction {case_detail['txn_id']} not found")
    else:
        transaction_str = ""
        for transaction in case_transaction_details:
            transaction_str += ", ".join(
                f"{k}={v}" for k, v in dict(transaction).items()
            )
        response_text.append("Disputed transaction\n" + transaction_str)

    if not case_events:
        response_text.append(f"Events not found for case {case_id}")
    else:
        event_str = ""
        for event in case_events:
            event_str += (
                f"{event['event_date']} {event['event_type']}: {event['detail']}\n"
            )
        response_text.append("Events\n" + event_str.rstrip())

    return "\n\n".join(response_text)


@tool
def count_days(start: str, end: str, business: bool = True) -> str:
    """Count the days between two dates, e.g. notice date to provisional credit.

    Business days (default) skip weekends and federal holidays (2016-2027).
    The start date is day 0: the count covers the days after it, up to and
    including the end date. Use it to check a deadline such as "within 10
    business days" or "within 60 days".

    Args:
        start: First date, 'YYYY-MM-DD' (e.g. the notice date).
        end: Last date, 'YYYY-MM-DD', on or after start.
        business: True for business days, False for calendar days.
    """
    holiday_list = fetch_holidays()
    years = {d.year for d in holiday_list}
    start_date = parse_date(start)
    end_date = parse_date(end)
    if business:
        for d in (start_date, end_date):
            if d is not None and d.year not in years:
                return f"No holiday calendar for {d.year} (covers 2016-2027)"
    try:
        n = _count_days(start, end, holiday_list, business)
        if business:
            return f"{n} business days from {start} to {end}"
        return f"{n} calendar days from {start} to {end}"
    except ValueError as e:
        return f"Error: {e}"


@functools.cache
def fetch_holidays() -> dict[date, str]:
    """Federal holidays from the case DB (read-only), {date: name}; loaded once."""
    conn = sqlite3.connect(f"file:{CASE_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    holiday_list = conn.execute("SELECT date, name FROM holidays").fetchall()
    conn.close()
    full_holiday_date = dict(sorted((parse_date(d), name) for d, name in holiday_list))
    return full_holiday_date


@tool
def add_days(start: str, days: int, business: bool = True) -> str:
    """The date a number of days after a start date, e.g. a deadline.

    Business days (default) skip weekends and federal holidays (2016-2027).
    The start date is day 0, so "10 business days after notice" is
    add_days(notice_date, 10). Returns the date and its weekday.

    Args:
        start: Start date, 'YYYY-MM-DD' (e.g. the date the notice was received).
        days: How many days to add, 0 or more.
        business: True for business days, False for calendar days.
    """
    holiday_list = fetch_holidays()
    years = {d.year for d in holiday_list}
    start_date = parse_date(start)
    if business and start_date is not None and start_date.year not in years:
        return f"No holiday calendar for {start_date.year} (covers 2016-2027)"
    try:
        result = _add_days(start, days, holiday_list, business)
        if business:
            if result.year not in years:
                return f"No holiday calendar for {result.year} (covers 2016-2027)"
            return f"{result} ({result:%A}) is {days} business days after {start}"
        return f"{result} ({result:%A}) is {days} calendar days after {start}"
    except ValueError as e:
        return f"Error: {e}"


IN_FORCE = "v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)"


@tool
def related_documents(doc_id: str, runtime: ToolRuntime[QuestionContext]) -> str:
    """Links between documents, in force on the question's date.

    Use it when a question names a document, to find later memos or
    bulletins that change, supersede or retire it, and the documents and
    regulation sections it refers to. Links are found by doc_id and
    regulation citations in the text (e.g. "CPS-SOP-211", "1005.11"); read
    the linked document with search_policies before citing it.

    Args:
        doc_id: The document id, e.g. "CPS-SOP-211" or "REG-E-1005.11".
    """
    as_of = runtime.context.as_of
    conn = sqlite3.connect(f"file:{runtime.context.db_path}?mode=ro", uri=True)
    incoming = conn.execute(
        "SELECT DISTINCT v.doc_id, v.version, l.kind FROM links l"
        " JOIN versions v ON v.version_id = l.from_version_id"
        f" WHERE l.to_doc_id = ? AND {IN_FORCE} ORDER BY v.doc_id, v.version",
        (doc_id, as_of, as_of),
    ).fetchall()
    outgoing = conn.execute(
        "SELECT DISTINCT l.to_doc_id, l.kind FROM links l"
        " JOIN versions v ON v.version_id = l.from_version_id"
        f" WHERE v.doc_id = ? AND {IN_FORCE} ORDER BY l.to_doc_id",
        (doc_id, as_of, as_of),
    ).fetchall()
    conn.close()
    if not incoming and not outgoing:
        return f"No links for {doc_id} on {as_of}"

    lines = [f"{doc_id} on {as_of}"]
    changed_by = [
        f"  {src} v{ver} ({kind})"
        for src, ver, kind in incoming
        if kind in ("changes", "supersedes", "retires")
    ]
    if changed_by:
        lines.append(
            "Changed by (documents in force that change, supersede or retire it):"
        )
        lines.extend(changed_by)
    cited_by = [
        f"{src} v{ver}" for src, ver, kind in incoming if kind == "cites_regulation"
    ]
    if cited_by:
        lines.append("Cited by: " + ", ".join(cited_by))
    mentioned_by = {(src, ver) for src, ver, kind in incoming if kind == "mentions"}
    if mentioned_by:
        lines.append(f"Mentioned by {len(mentioned_by)} other documents.")
    refers = [f"{to} ({kind})" for to, kind in outgoing if kind != "mentions"]
    mentions = {to for to, kind in outgoing if kind == "mentions"}
    if refers or mentions:
        text = "Refers to: " + (", ".join(refers) if refers else "no changes")
        if mentions:
            text += f"; mentions {len(mentions)} others"
        lines.append(text)
    return "\n".join(lines)
