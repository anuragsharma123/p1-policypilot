"""Read each file's header (Document ID, Version, Effective date, ...) with the
reader for its extension and attach it to the FileRecord.
"""

from policypilot.model import FileRecord
from policypilot.reader import (
    docx_reader,
    eml_reader,
    html_reader,
    md_reader,
    pdf_reader,
)

READERS = {
    ".docx": docx_reader.read_header,
    ".pdf": pdf_reader.read_header,
    ".md": md_reader.read_header,
    ".html": html_reader.read_header,
    ".eml": eml_reader.read_header,
}


def attach_headers(records: list[FileRecord]) -> None:
    """Read each record's header with the reader for its file extension.

    Sets record.header in place; unsupported extensions keep header=None.
    """
    for record in records:
        reader = READERS.get(record.path.suffix)
        if reader is not None:
            header = reader(record.root / record.path)
            record.header = header
