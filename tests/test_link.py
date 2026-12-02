from pathlib import Path

import pytest

from policypilot.ingest.header import attach_headers
from policypilot.ingest.link import get_doc_type_from_id
from policypilot.ingest.normalize import normalize
from policypilot.ingest.reconcile import load_registry, reconcile
from policypilot.ingest.walk import walk


def test_check_name_matching_procedure():
    h = get_doc_type_from_id("CPS-SOP-211")
    assert h == "procedure"


def test_check_name_matching_customer_facing():
    h = get_doc_type_from_id("LTR-03")
    assert h == "customer_facing"


def test_check_name_matching_report():
    h = get_doc_type_from_id("QA-RPT-2022")
    assert h == "report"


def test_check_name_matching_training():
    h = get_doc_type_from_id("XLS-ESC-v4")
    assert h == "training"


def test_check_name_matching_law():
    h = get_doc_type_from_id("REG-E-1005.11")
    assert h == "law"


def test_check_name_matching_none():
    h = get_doc_type_from_id("NOPE-1")
    assert h is None


@pytest.fixture(scope="module")
def final_records():
    records, _ = walk(Path("data/corpus"))
    attach_headers(records)
    registry = load_registry(Path("data/registry/dms_export.csv"))
    entries = []
    for record in records:
        final, _ = reconcile(normalize(record), registry.get(str(record.path)))
        entries.append(final)
    return entries


def test_every_corpus_doc_id_has_a_type(final_records):
    missing = {
        r.doc_id
        for r in final_records
        if r.doc_id and get_doc_type_from_id(r.doc_id) is None
    }
    assert missing == set()
