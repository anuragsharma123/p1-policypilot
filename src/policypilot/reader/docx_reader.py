"""Word (.docx) reader: header from the metadata table or key lines, and the
body as headings, paragraphs, list items and table rows.
"""

import re
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.table import Table
from docx.text.paragraph import Paragraph

from policypilot.model import Block

# A "Key: value" header line, e.g. "Effective Date: 2023-06-05".
# Group 1 = key: starts with a letter, then up to 39 letters, spaces or / ( ) & -
# Group 2 = value: everything after the colon (leading spaces skipped).
KEY_LINE = re.compile(r"^([A-Za-z][A-Za-z /()&-]{0,39}):\s*(.+)$")
TABLE_EXPECTED_HEADER = ["Document ID", "Memo ID"]
LINE_EXPECTED_HEADER = ["Version", "Document ID", "Memo ID"]


def read_header(doc_path: Path) -> dict[str, str] | None:
    """Read the header of a .docx: a header table first, else the leading 'Key: value' lines."""
    if not doc_path.exists():
        raise FileNotFoundError(f"Header file not found: {doc_path}")
    doc = Document(doc_path)
    table_dict = _header_from_table(doc)
    if table_dict is not None:
        return table_dict
    else:
        return _header_from_lines(doc)


def _header_from_table(doc: DocxDocument) -> dict[str, str] | None:
    """Return the first table whose first column holds Document ID or Memo ID, as a dict."""
    for table in doc.tables:
        # check if for rows to have one of the TABLE_EXPECTED_HEADER header as key
        if len(table.rows) >= 2 and any(
            row.cells[0].text.strip() in TABLE_EXPECTED_HEADER for row in table.rows[1:]
        ):
            header = {}
            for row in table.rows[1:]:
                row_key = row.cells[0].text
                row_value = row.cells[1].text
                header[row_key.strip()] = row_value.strip()
            return header
    return None


def _header_from_lines(doc: DocxDocument) -> dict[str, str] | None:
    """Read 'Key: value' lines from the first 10 paragraphs.

    Stops at the first non-key line after the header starts; requires
    Version, Document ID or Memo ID.
    """
    doc_para = doc.paragraphs
    lines = [p.text.strip() for p in doc_para if p.text.strip()]
    header = {}
    for line in lines[:10]:
        parsed = _parse_key_line(line)
        if parsed:
            key, value = parsed
            header[key] = value
        elif header:
            break
    if any(f in header for f in LINE_EXPECTED_HEADER):
        return header
    return None


def _parse_key_line(line: str) -> tuple[str, str] | None:
    """Split a 'Key: value' line into (key, value), or None if it is not one."""
    matched = KEY_LINE.match(line.strip())
    if matched:
        return (matched.group(1), matched.group(2))
    return None


def read_body(doc_path: Path) -> list[Block]:
    """Read the body of a .docx as headings, list items, paras and table rows, in order.

    Walks the raw body XML so tables stay where they sit between paragraphs
    (doc.paragraphs and doc.tables would lose that order). Empty paragraphs and
    page settings (sectPr) are skipped.
    """
    doc_block_list: list[Block] = []
    if not doc_path.exists():
        raise FileNotFoundError(f"Body file not found: {doc_path}")
    doc_body = Document(doc_path)
    for block in doc_body.element.body:
        if block.tag == qn("w:p"):
            para = Paragraph(block, doc_body)
            if para.text.strip() == "":
                continue
            heading_block = heading_level(para)
            list_block = is_list_item(para)
            if heading_block is not None:
                # map heading
                doc_block_list.append(
                    Block(
                        text=para.text.strip(),
                        kind="heading",
                        level=heading_block,
                    )
                )
            elif list_block:
                doc_block_list.append(
                    Block(
                        text=para.text.strip(),
                        kind="list_item",
                        level=0,
                    )
                )
            else:
                doc_block_list.append(
                    Block(
                        text=para.text.strip(),
                        kind="para",
                        level=0,
                    )
                )
        elif block.tag == qn("w:tbl"):
            table_data = table_rows(block, doc_body)
            doc_block_list.extend(table_data)

    return doc_block_list


def heading_level(p: Paragraph) -> int | None:
    """Return the heading level from the style name ("Heading 2" -> 2), else None."""
    name = p.style.name if p.style is not None else ""
    if name.startswith("Heading "):
        try:
            return int(name.split()[-1])  # 'Heading 2' → 2
        except ValueError:
            return None
    return None


def list_info(p: Paragraph) -> bool:
    """True when the paragraph has Word numbering (a numPr), i.e. a bullet or number."""
    pPr = p._p.pPr
    numPr = pPr.find(qn("w:numPr")) if pPr is not None else None
    return numPr is not None


def is_list_item(p: Paragraph) -> bool:
    """True for a list paragraph: Word numbering or a "List ..." style."""
    name = p.style.name if p.style is not None else ""
    return list_info(p) or name.startswith("List")


def table_rows(p: BaseOxmlElement, doc: DocxDocument) -> list[Block]:
    """Turn a raw table element into one table_row block per row: "| a | b |"."""
    table_row_list: list[Block] = []
    table = Table(p, doc)
    for row in table.rows:
        table_row_list.append(
            Block(
                text="| "
                + " | ".join([cell.text.strip() for cell in row.cells])
                + " |",
                kind="table_row",
                level=0,
            )
        )
    return table_row_list
