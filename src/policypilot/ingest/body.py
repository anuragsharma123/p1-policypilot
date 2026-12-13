"""Read a file's body into Blocks (heading, paragraph, list item, table row),
with the reader chosen by file extension.
"""

from policypilot.model import Block, FileRecord
from policypilot.reader import (
    docx_reader,
    eml_reader,
    html_reader,
    md_reader,
    pdf_reader,
)

READERS = {
    ".docx": docx_reader.read_body,
    ".pdf": pdf_reader.read_body,
    ".md": md_reader.read_body,
    ".html": html_reader.read_body,
    ".eml": eml_reader.read_body,
}


def read_body(record: FileRecord) -> list[Block]:
    """Read one file's body with the reader for its extension.

    Returns [] when the format has no body reader (xlsx, pptx).
    """
    reader = READERS.get(record.path.suffix)
    if reader is not None:
        block_list: list[Block] = reader(record.root / record.path)
        return block_list
    else:
        return []
