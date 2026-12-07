import re
from email import policy
from email.parser import BytesParser
from pathlib import Path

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
