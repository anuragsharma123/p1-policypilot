"""Email (.eml) reader: header from the mail fields (Date, From, To, Subject)
with the EML-nnn id from the file name, and the body text.
"""

import re
from email import policy
from email.parser import BytesParser
from pathlib import Path

from policypilot.model import Block

# The doc_id at the start of an email filename, e.g. "EML-001 Question on ...eml" -> "EML-001".
EML_ID = re.compile(r"^(EML-\d+)")
FIELDS_TO_READ = ["Date", "From", "To", "Subject"]


def read_header(eml_path: Path) -> dict[str, str] | None:
    """Read Date/From/To/Subject from an email; Document ID comes from the EML-nnn filename."""
    if not eml_path.exists():
        raise FileNotFoundError(f"Header file not found: {eml_path}")
    headers = {}
    with open(eml_path, "rb") as f:
        msg = BytesParser(policy=policy.default).parse(f)
    for key, value in msg.items():
        if key in FIELDS_TO_READ:
            headers[key] = str(value).strip()
    matched = EML_ID.search(eml_path.name)
    if matched:
        headers["Document ID"] = matched.group(1)
    if not headers:
        return None
    return headers


def read_body(eml_path: Path) -> list[Block]:
    """Read the plain-text body of an email as paras, split on blank lines.

    A thread keeps every message, each starting with its own "From: ... Subject: ..."
    block. "---" separators are skipped and whitespace is collapsed to single spaces.
    """
    if not eml_path.exists():
        raise FileNotFoundError(f"Body file not found: {eml_path}")
    eml_block_list: list[Block] = []
    with open(eml_path, "rb") as f:
        msg = BytesParser(policy=policy.default).parse(f)
    body = msg.get_body(preferencelist=("plain",))
    text = body.get_content()
    raw_block = text.split("\n\n")
    for line in raw_block:
        line = line.strip()
        if line == "" or line == "---":
            continue
        eml_block_list.append(
            Block(
                text=" ".join(line.split()),
                kind="para",
                level=0,
            )
        )
    return eml_block_list
