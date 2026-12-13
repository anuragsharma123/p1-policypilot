"""HTML (wiki page) reader: header from the 'Key: value' lines in the content
div (doc_id from the title line if missing), and the body as headings,
paragraphs and list items.
"""

import re
from pathlib import Path

from bs4 import BeautifulSoup

from policypilot.model import Block
from policypilot.reader.docx_reader import _parse_key_line

# A doc_id at the start of the page title, e.g. "WI-036 — Attaching evidence".
# Group 1 = the id: capital letters, then one or more "-PART" pieces (WI-036, CPS-SOP-211).
# It must be followed by a dash (— or –) or a colon, or by " - " with spaces.
TITLE_NAME = re.compile(r"^([A-Z]+(?:-[A-Z0-9]+)+)(?:\s*[—–:]|\s+-\s)")


def read_header(html_path: Path) -> dict[str, str] | None:
    """Read the 'Key: value' header lines from the wiki page's content div.

    When there is no Document ID key, it is taken from the title line
    (e.g. 'WI-036 — ...').
    """
    header = {}
    if not html_path.exists():
        raise FileNotFoundError(f"Header file not found: {html_path}")
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    content = soup.find("div", class_="content")
    if content is None:
        return None
    line_list = get_lines_as_list(content)
    for line in line_list:
        parsed = _parse_key_line(line)
        if parsed:
            key, value = parsed
            header[key] = value
        elif header:
            break
    if "Document ID" not in header:
        matched = TITLE_NAME.search(line_list[0])
        if matched:
            header["Document ID"] = matched.group(1)
    if not header:
        return None
    return header


def get_lines_as_list(content) -> list[str] | None:
    """Return the content div's text as non-empty, stripped lines (<br> counts as a new line).

    Returns None when the div has no text.
    """
    for br in content.find_all("br"):
        br.replace_with("\n")
    text = content.get_text()

    line_list: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        line_list.append(line)
    if not line_list:
        return None
    return line_list


def read_body(html_path: Path) -> list[Block]:
    """Read the wiki page's content div as headings, paras, list items and table rows.

    Tags are taken in page order. An <li> that wraps a <p> is skipped so its text
    is kept once (as the p). Runs of whitespace are collapsed to one space; each
    table row becomes "| a | b |".
    """
    html_block_list: list[Block] = []
    if not html_path.exists():
        raise FileNotFoundError(f"Body file not found: {html_path}")
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    for el in soup.body.find("div", class_="content").find_all(recursive=True):
        if el.name == "table":
            for row in el.find_all("tr"):
                html_block_list.append(
                    Block(
                        text="| "
                        + " | ".join(
                            c.get_text(strip=True) for c in row.find_all(["td", "th"])
                        )
                        + " |",
                        kind="table_row",
                        level=0,
                    )
                )
        elif el.name in ("h1", "h2", "h3"):
            html_block_list.append(
                Block(
                    text=" ".join(el.text.split()),
                    kind="heading",
                    level=int(el.name[1]),
                )
            )
        elif el.name == "p":
            html_block_list.append(
                Block(
                    text=" ".join(el.text.split()),
                    kind="para",
                    level=0,
                )
            )
        elif el.name == "li":
            if el.find("p") is not None:
                continue
            html_block_list.append(
                Block(
                    text=" ".join(el.text.split()),
                    kind="list_item",
                    level=0,
                )
            )
    return html_block_list
