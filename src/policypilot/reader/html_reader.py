import re
from pathlib import Path

from bs4 import BeautifulSoup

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
    if not html_path.exists():
        raise FileNotFoundError(f"Header file not found: {html_path}")
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    content = soup.find("div", class_="content")
    if content is None:
        return None
    for br in content.find_all("br"):
        br.replace_with("\n")
    text = content.get_text()
    header = {}
    line_list = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        line_list.append(line)
    if not line_list:
        return None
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
