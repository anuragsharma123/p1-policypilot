"""PDF reader: header from the running header and date lines, and the body
lines with wrapped lines joined.
"""

import re
from collections.abc import Callable
from pathlib import Path

from pypdf import PageObject, PdfReader

from policypilot.model import Block
from policypilot.reader.docx_reader import _parse_key_line

# A date row with a label, e.g. "Effective Date 2022-03-01" or "Issue date: March 1, 2022".
# Group 1 = label: starts with Effective / Issue / Issued / Edition and ends with "date".
# The colon is optional (table rows have none). Group 2 = the date text.
DATE_KEY_COLON = re.compile(
    r"^((?:Effective|Issue|Issued|Edition)[A-Za-z /]*[Dd]ate):?\s+(.+)$"
)
# A date inside a sentence, e.g. "Version 4 — Effective January 1, 2025".
# Group 1 = the long-form date after "Effective": Month D, YYYY.
DATE_KEY_PLAIN_TEST = re.compile(r"Effective\s+([A-Z][a-z]+\s\d{1,2},\s\d{4})")


def read_header(pdf_path: Path) -> dict[str, str] | None:
    """Read the header from the first page of a PDF.

    Running header gives ID/Version/Owner; dates come from 'Key: date' rows,
    else from an 'Effective <date>' sentence. Scanned PDFs (no text) give None.
    """
    if not pdf_path.exists():
        raise FileNotFoundError(f"Header file not found: {pdf_path}")
    reader = PdfReader(pdf_path)
    line_list = _read_page_lines(reader.pages[0])
    if not line_list:
        return None
    header = _parse_running_header(line_list)
    # parse dates come in two form with header as : and other added in plain text format.
    dates = _parse_rest_of_page_for_dates(line_list, _parse_dates_lines)
    if not dates:
        dates = _parse_rest_of_page_for_dates(line_list, _parse_dates_between_lines)
    header.update(dates)
    return header


def _read_page_lines(page: PageObject) -> list[str]:
    """Return the non-empty text lines of one page, as extracted.

    Lines are not stripped: a trailing space marks a line that wraps on to the
    next one, which read_body needs. Header parsing strips each line itself.
    """
    text = page.extract_text()
    line_list = []
    if not text:
        return []
    for line in text.splitlines():
        if not line.strip():
            continue
        line_list.append(line)
    return line_list


def _parse_running_header(line_list: list[str]) -> dict[str, str]:
    """Parse the running header lines ('... · ID · Version N', then '· Key: value' parts).

    Returns {} when the first line does not have that layout.
    """
    header = {}
    header_line = line_list[0].split("·")
    # parse first line to get id and version from first line
    if len(header_line) != 3:
        return {}
    header["Document ID"] = header_line[1].strip()
    header["Version"] = header_line[2].strip().split(" ")[1]

    # parse second line to get other details
    rest_of_line = line_list[1].split("·")
    for line in rest_of_line:
        parsed = _parse_key_line(line)
        if parsed:
            key, value = parsed
            header[key] = value
    return header


def _parse_rest_of_page_for_dates(
    line_list: list[str], parse_dates: Callable[[str], tuple[str, str] | None]
) -> dict[str, str]:
    """Collect date lines after the running header with the given parser (first match wins)."""
    dates = {}
    for line in line_list[2:]:
        parsed_dates = parse_dates(line)
        if parsed_dates:
            key, value = parsed_dates
            if key not in dates:
                dates[key] = value
    return dates


def _parse_dates_lines(line: str) -> tuple[str, str] | None:
    """Match a date row such as 'Effective Date: ...' or 'Issue date ...'."""
    matched = DATE_KEY_COLON.match(line.strip())
    if matched:
        return (matched.group(1), matched.group(2))
    return None


def _parse_dates_between_lines(line: str) -> tuple[str, str] | None:
    """Match a sentence date such as 'Effective January 1, 2025' as 'Effective Date'."""
    matched = DATE_KEY_PLAIN_TEST.search(line.strip())
    if matched:
        return ("Effective Date", matched.group(1))
    return None


def read_body(pdf_path: Path) -> list[Block]:
    """Read the body of a .pdf as paras and list items, page by page.

    The first 2 lines of each page (the running header) are dropped, wrapped
    lines are joined, and lines starting with a bullet become list items (bullet
    removed). Scanned PDFs have no text layer and give [].
    """
    if not pdf_path.exists():
        raise FileNotFoundError(f"Body file not found: {pdf_path}")
    reader = PdfReader(pdf_path)
    pdf_block = []
    for page in reader.pages:
        all_lines = _read_page_lines(page)
        actual_lines = join_wrapped(all_lines[2:])
        for line in actual_lines:
            kind = ""
            if line.startswith("\uf0b7"):
                line = line.removeprefix("\uf0b7").lstrip()
                kind = "list_item"
            else:
                kind = "para"
            pdf_block.append(
                Block(
                    text=line,
                    kind=kind,
                    level=0,
                )
            )
    return pdf_block


def join_wrapped(lines: list[str]) -> list[str]:
    """Join lines that wrap: a line ending with a space continues on the next one.

    e.g. ["Provisional Credit ", "Reversals"] -> ["Provisional Credit Reversals"].
    """
    result: list[str] = []
    buf = ""
    for line in lines:
        buf += line
        if not line.endswith(" "):  # no trailing space means the line is complete
            result.append(buf)
            buf = ""
    if buf:  # the last line ended with a space and had nothing after it
        result.append(buf.rstrip())
    return result
