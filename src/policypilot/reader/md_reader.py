import re
from pathlib import Path

# The front matter block between two "---" lines at the top of a regulation file.
# Group 1 = the "key: value" lines inside it. MULTILINE lets ^ and $ match at each
# line; DOTALL lets .*? run across lines (non-greedy, so it stops at the first closing ---).
FRONT_MATTER_CONTENT = re.compile(
    r"^-{3,}\s*\n(.*?)\n-{3,}\s*$", re.MULTILINE | re.DOTALL
)


def read_header(doc_path: Path) -> dict[str, str] | None:
    """Read the front matter of a regulation .md file."""
    if not doc_path.exists():
        raise FileNotFoundError(f"Header file not found: {doc_path}")
    text = doc_path.read_text(encoding="utf-8")
    if text:
        header = _parse_front_matter(text)
        return header
    return None


def _parse_front_matter(text: str) -> dict[str, str] | None:
    """Parse the '---' front matter block into a dict (quotes stripped)."""
    matched_front_matter = FRONT_MATTER_CONTENT.search(text.strip())
    if matched_front_matter:
        header = {}
        matter_block = matched_front_matter.group(1).splitlines()
        for line in matter_block:
            parsed = line.split(": ", 1)
            if len(parsed) == 2:
                key, value = parsed
                header[key] = value.strip().strip('"').strip("'")
        return header
    return None
