from pathlib import Path

import pytest

from policypilot.ingest.header import attach_headers
from policypilot.ingest.walk import walk
from policypilot.model import FileRecord


@pytest.fixture(scope="module")
def corpus_records():
    records, _ = walk(Path("data/corpus"))
    attach_headers(records)
    return records


def _find(records: list[FileRecord], rel_path: Path) -> FileRecord:
    return next(record for record in records if record.path == rel_path)


def test_cps_sop_211_v2_header(corpus_records):
    found = _find(
        corpus_records,
        Path(
            "sharepoint/Disputes Ops Library/Procedures/CPS-SOP-211 Provisional Credit.docx"
        ),
    )
    assert found.header["Document ID"] == "CPS-SOP-211"
    assert found.header["Version"] == "2.0"


def test_cps_sop_211_v1_header(corpus_records):
    found = _find(
        corpus_records,
        Path(
            "sharepoint/Disputes Ops Library/Procedures/_Versions/CPS-SOP-211 Provisional Credit v1.docx"
        ),
    )
    assert found.header["Document ID"] == "CPS-SOP-211"
    assert found.header["Version"] == "1.0"


def test_eml_header(corpus_records):
    found = _find(
        corpus_records,
        Path("email/2024-07/EML-012 Letters still going by mail-.eml"),
    )
    assert found.header["Document ID"] == "EML-012"


def test_docx_header_count(corpus_records):
    count = sum(
        1
        for record in corpus_records
        if record.path.suffix == ".docx" and record.header is not None
    )
    assert count == 158


def test_pdf_header_count(corpus_records):
    count = sum(
        1
        for record in corpus_records
        if record.path.suffix == ".pdf" and record.header is not None
    )
    assert count == 59


def test_html_header_count(corpus_records):
    count = sum(
        1
        for record in corpus_records
        if record.path.suffix == ".html" and record.header is not None
    )
    assert count == 98


def test_eml_header_count(corpus_records):
    count = sum(
        1
        for record in corpus_records
        if record.path.suffix == ".eml" and record.header is not None
    )
    assert count == 20
