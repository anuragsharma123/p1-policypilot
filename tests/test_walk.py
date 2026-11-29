from pathlib import Path

from policypilot.ingest.walk import classify, walk


def test_file_classification_policy():
    path = Path(
        "data/corpus/policy-portal/Policies/POL-001 Consumer Error Resolution Policy (Electronic Fund Transfers and Card Disputes) v4.pdf"
    )
    h = classify(path.relative_to("data/corpus"))
    assert h == ("PolicyHub", True)


def test_file_classification_sharepoint():
    path = Path(
        "data/corpus/sharepoint/Consumer Compliance Committee/Minutes/2019/CCC-MIN-2019-02.docx"
    )
    h = classify(path.relative_to("data/corpus"))
    assert h == ("Consumer Compliance Committee", True)


def test_file_classification_shared_drive():
    path = Path(
        "data/corpus/shared-drive/S_CPS_Disputes/Disputes Escalation Matrix (v3).xlsx"
    )
    h = classify(path.relative_to("data/corpus"))
    assert h == ("Shared drive", False)


def test_file_classification_none():
    h = classify(Path("teams/x.docx"))
    assert h is None


def test_walk_corpus():
    records, quarantined = walk(Path("data/corpus"))
    assert len(records) == 364
    assert len(quarantined) == 0
