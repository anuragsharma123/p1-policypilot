"""Markdown reader: header from the YAML front matter and the body as headings,
paragraphs and list items.
"""

import re
from pathlib import Path

from policypilot.model import Block

# The front matter block between two "---" lines at the top of a regulation file.
# Group 1 = the "key: value" lines inside it. MULTILINE lets ^ and $ match at each
# line; DOTALL lets .*? run across lines (non-greedy, so it stops at the first closing ---).
FRONT_MATTER_CONTENT = re.compile(
    r"^-{3,}\s*\n(.*?)\n-{3,}\s*$", re.MULTILINE | re.DOTALL
)

# A markdown heading line, e.g. "### (c) Time limits".
# Group 1 = the 1 to 4 "#" signs (their count is the heading level).
# Group 2 = the heading text after the spaces.
HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
# An eCFR editorial note block, e.g. "> Link to an amendment published at 81 FR 84326". It starts with ">"
# and is not part of the regulation text, so it is skipped.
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
    """Read the body of a regulation .md as headings and paragraphs, in order.

    The text is split on blank lines. The front matter block and ">" notes are
    skipped; "#" lines become headings (level = number of "#"), the rest paras.
    """
    md_block_list: list[Block] = []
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
                md_block_list.append(
                    Block(
                        text=matched_header_matter.group(2),
                        kind="heading",
                        level=parsed_hash,
                    )
                )
            else:
                if matched_skip_line is None:
                    md_block_list.append(
                        Block(text=block.strip(), kind="para", level=0)
                    )
    return md_block_list
