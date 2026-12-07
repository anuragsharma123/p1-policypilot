import re
from pathlib import Path

from policypilot.model import Block

# The front matter block between two "---" lines at the top of a regulation file.
# Group 1 = the "key: value" lines inside it. MULTILINE lets ^ and $ match at each
# line; DOTALL lets .*? run across lines (non-greedy, so it stops at the first closing ---).
FRONT_MATTER_CONTENT = re.compile(
    r"^-{3,}\s*\n(.*?)\n-{3,}\s*$", re.MULTILINE | re.DOTALL
)

HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
SKIPPED_LINE = re.compile(r"^>")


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


def read_body(doc_path: Path) -> list[Block]:
    """Read the body of a .md"""
    md_block_label: list[Block] = []
    if not doc_path.exists():
        raise FileNotFoundError(f"Body file not found: {doc_path}")
    text = doc_path.read_text(encoding="utf-8")
    split_blocks = text.strip().split("\n\n")
    for block in split_blocks:
        matched_front_matter = FRONT_MATTER_CONTENT.search(block.strip())
        # skip header matter
        if matched_front_matter is None:
            matched_header_matter = HEADING.search(block.strip())
            matched_skip_line = SKIPPED_LINE.search(block.strip())
            if matched_header_matter:
                parsed_hash = len(matched_header_matter.group(1))
                header_block = Block(
                    text=matched_header_matter.group(2),
                    kind="heading",
                    level=parsed_hash,
                )
                md_block_label.append(header_block)
            else:
                if matched_skip_line is None:
                    para_block = Block(text=block.strip(), kind="para", level=0)
                    md_block_label.append(para_block)
    return md_block_label
