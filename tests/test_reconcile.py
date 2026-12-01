from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from policypilot.ingest.header import attach_headers
from policypilot.ingest.normalize import normalize
from policypilot.ingest.reconcile import load_registry, reconcile
from policypilot.ingest.walk import walk
from policypilot.model import FileRecord, NormalizedRecord


@pytest.fixture(scope="module")
def corpus_entries():
    records, _ = walk(Path("data/corpus"))
    attach_headers(records)
    registry = load_registry(Path("data/registry/dms_export.csv"))
    entries = []
    for record in records:
        _, found = reconcile(normalize(record), registry.get(str(record.path)))
        entries.extend(found)
    return entries


def test_registry_data_count():
    t = load_registry(Path("data/registry/dms_export.csv"))
    assert len(t) == 364


def test_registry_duplicate_keeps_latest_version():
    t = load_registry(Path("data/registry/dms_export.csv"))
    row = t["sharepoint/Disputes Ops Library/Reference/Approval Authority Matrix.xlsx"]
    assert row["version"] == "2"


def _nrec(
    path: str,
    doc_id=None,
    version=None,
    valid_from=None,
    owner=None,
    title=None,
    source_system="test",
) -> NormalizedRecord:
    file = FileRecord(
        root=Path("data/corpus"),
        path=Path(path),
        sha256="x",
        source_system=source_system,
        is_official=True,
    )
    return NormalizedRecord(
        file=file,
        doc_id=doc_id,
        version=version,
        valid_from=valid_from,
        owner=owner,
        title=title,
        replaces=None,
    )


def test_reconcile_agree_no_entries():
    n = _nrec("a.docx", "CPS-SOP-211", 1, date(2023, 6, 5), "Luis Carvajal", "T")
    row = {
        "doc_id": "CPS-SOP-211",
        "version": "1",
        "effective_date": "2023-06-05",
        "owner": "Luis Carvajal",
        "title": "T",
    }
    final, entries = reconcile(n, row)
    assert entries == []
    assert final.version == 1


def test_reconcile_registry_fills():
    n = _nrec("LTR-03.docx")
    row = {"doc_id": "LTR-03", "version": "2", "effective_date": "2020-01-01"}
    final, entries = reconcile(n, row)
    assert entries == []
    assert final.doc_id == "LTR-03"
    assert final.version == 2
    assert final.valid_from == date(2020, 1, 1)


def test_reconcile_email_version_default():
    n = _nrec("EML-001.eml", doc_id="EML-001", valid_from=date(2018, 7, 9))
    final, entries = reconcile(n, {"version": ""})
    assert final.version == 1
    assert [e.reason for e in entries] == ["default"]


def test_reconcile_missing_date():
    n = _nrec("IA-2025-02.pdf")
    final, entries = reconcile(n, {"doc_id": "IA-2025-02", "version": "1"})
    assert final.valid_from is None
    assert [(e.field, e.reason) for e in entries] == [("valid_from", "missing")]


def test_reconcile_regulation_no_row():
    n = _nrec(
        "regulations/reg-e/1005.11/2017-01-01.md",
        doc_id="REG-E-1005.11",
        valid_from=date(2017, 1, 1),
        source_system="eCFR",
    )
    final, entries = reconcile(n, None)
    assert final.version is None
    assert entries == []


def test_reconcile_owner_trimmed_and_disagree():
    n = _nrec(
        "DOP-219 v1.docx",
        doc_id="DOP-219",
        version=1,
        valid_from=date(2017, 3, 1),
        owner="Gregory Hale, SVP, Director of Disputes Operations",
    )
    final, entries = reconcile(n, {"owner": "Priya Raman"})
    assert final.owner == "Gregory Hale"
    assert len(entries) == 1
    assert entries[0].reason == "disagree"
    assert (
        entries[0].header_value == "Gregory Hale, SVP, Director of Disputes Operations"
    )


def test_reconcile_owner_title_only_no_entry():
    n = _nrec(
        "x.docx",
        doc_id="X",
        version=1,
        valid_from=date(2020, 1, 1),
        owner="Darnell Price, Manager, Operations Training",
    )
    final, entries = reconcile(n, {"owner": "Darnell Price"})
    assert final.owner == "Darnell Price"
    assert entries == []


def test_reconcile_file_only():
    n = _nrec("shared-drive/S_CPS_Disputes/Metrics/Disputes Monthly Metrics 2021.xlsx")
    final, entries = reconcile(n, {"doc_id": "", "version": "", "effective_date": ""})
    assert final.version is None
    assert [e.reason for e in entries] == ["file_only"]


def test_reconcile_corpus_log_count(corpus_entries):
    assert len(corpus_entries) == 53


def test_reconcile_corpus_reasons(corpus_entries):
    counts = Counter((e.field, e.reason) for e in corpus_entries)
    assert counts == {
        ("title", "disagree"): 24,
        ("version", "default"): 21,
        ("record", "file_only"): 6,
        ("valid_from", "missing"): 1,
        ("owner", "disagree"): 1,
    }
