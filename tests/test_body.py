from collections import Counter
from pathlib import Path

import pytest

from policypilot.ingest.body import read_body
from policypilot.ingest.pipeline import run_baseline
from policypilot.ingest.walk import walk
from policypilot.model import FileRecord
from policypilot.reader import (
    docx_reader,
    eml_reader,
    html_reader,
    md_reader,
    pdf_reader,
)


@pytest.fixture(scope="module")
def corpus_records():
    records, _ = walk(Path("data/corpus"))
    return records


def _first(records: list[FileRecord], suffix: str) -> FileRecord:
    return next(r for r in records if r.path.suffix == suffix)


@pytest.mark.parametrize(
    ("suffix", "reader"),
    [
        (".docx", docx_reader.read_body),
        (".pdf", pdf_reader.read_body),
        (".html", html_reader.read_body),
        (".eml", eml_reader.read_body),
    ],
)
def test_read_body_uses_reader_for_suffix(corpus_records, suffix, reader):
    record = _first(corpus_records, suffix)
    assert read_body(record) == reader(record.root / record.path)


def test_read_body_md():
    records, _ = walk(Path("data/real"))
    record = _first(records, ".md")
    blocks = read_body(record)
    assert blocks == md_reader.read_body(record.root / record.path)
    assert blocks[0].kind == "heading"


@pytest.mark.parametrize("suffix", [".xlsx", ".pptx"])
def test_read_body_no_reader_gives_empty_list(corpus_records, suffix):
    assert read_body(_first(corpus_records, suffix)) == []


def test_read_body_every_version_content_file():
    # 486 versions: 464 have text; 7 scanned pdf, 7 xlsx and 8 pptx have none
    _, versions, _ = run_baseline()
    empty = Counter()
    for v in versions:
        blocks = read_body(v.content_file)
        assert isinstance(blocks, list)
        if not blocks:
            empty[v.content_file.path.suffix] += 1
    assert len(versions) == 486
    assert empty == {".pdf": 7, ".xlsx": 7, ".pptx": 8}
