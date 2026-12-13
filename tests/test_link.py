from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from policypilot.ingest.header import attach_headers
from policypilot.ingest.link import (
    add_valid_to,
    get_doc_type_from_id,
    group_versions,
    link_supersedes,
    number_regulations,
)
from policypilot.ingest.normalize import normalize
from policypilot.ingest.reconcile import load_registry, reconcile
from policypilot.ingest.walk import walk
from policypilot.model import FileRecord, NormalizedRecord, VersionRecord


def _reg(
    doc_id: str, valid_from: date, source_system: str = "eCFR"
) -> NormalizedRecord:
    file = FileRecord(
        root=Path("data/real"),
        path=Path(f"regulations/{doc_id}/{valid_from.isoformat()}.md"),
        sha256="x",
        source_system=source_system,
        is_official=True,
    )
    return NormalizedRecord(
        file=file,
        doc_id=doc_id,
        version=None,
        valid_from=valid_from,
        owner=None,
        title=None,
        replaces=None,
    )


REG_2021 = _reg("REG-E-1005.11", date(2021, 12, 30))
REG_2017 = _reg("REG-E-1005.11", date(2017, 1, 1))
REG_2019 = _reg("REG-E-1005.11", date(2019, 4, 1))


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


def test_number_regulations_sorted_by_date():
    out = number_regulations([REG_2021, REG_2017, REG_2019])  # given out of order
    by_date = {r.valid_from: r.version for r in out}
    assert by_date == {
        date(2017, 1, 1): 1,
        date(2019, 4, 1): 2,
        date(2021, 12, 30): 3,
    }


def test_number_regulations_restarts_per_doc():
    other = _reg("REG-E-1005.6", date(2018, 1, 1))
    out = number_regulations([REG_2019, other, REG_2017])
    by_key = {(r.doc_id, r.valid_from): r.version for r in out}
    assert by_key[("REG-E-1005.6", date(2018, 1, 1))] == 1
    assert by_key[("REG-E-1005.11", date(2017, 1, 1))] == 1
    assert by_key[("REG-E-1005.11", date(2019, 4, 1))] == 2


def test_number_regulations_leaves_non_regulations_alone():
    sop = replace(
        _reg("CPS-SOP-211", date(2023, 6, 5), source_system="Disputes Ops Library"),
        version=1,
    )
    out = number_regulations([sop, REG_2017])
    assert len(out) == 2
    assert next(r for r in out if r.doc_id == "CPS-SOP-211").version == 1


@pytest.fixture(scope="module")
def ecfr_records():
    records, _ = walk(Path("data/real"))
    attach_headers(records)
    registry = load_registry(Path("data/registry/dms_export.csv"))
    entries = []
    for record in records:
        if record.path.suffix == ".md":
            final, _ = reconcile(normalize(record), registry.get(str(record.path)))
            entries.append(final)
    return entries


def test_every_reg_has_a_version(ecfr_records):
    reg_record = number_regulations(ecfr_records)
    assert len(reg_record) == 132


def test_no_reg_version_is_none(ecfr_records):
    reg_record = number_regulations(ecfr_records)
    assert all(rec.version is not None for rec in reg_record)


def test_counter_per_doc(ecfr_records):
    reg_record = number_regulations(ecfr_records)
    count_list: dict[str, tuple[int, int]] = {}
    for record in reg_record:
        if record.doc_id not in count_list:
            count_list[record.doc_id] = (1, record.version)
        else:
            count, version = count_list[record.doc_id]
            if record.version > version:
                count_list[record.doc_id] = (count + 1, record.version)
            else:
                count_list[record.doc_id] = (count + 1, version)

    for count, max_version in count_list.values():
        assert count == max_version


REG_NONE = _reg(None, date(2020, 1, 1))


def test_doc_id_is_none():
    out = number_regulations([REG_NONE])
    assert len(out) == 1
    assert out[0].version is None


def test_group_version_with_three_version():
    reg1 = number_regulations([REG_2021, REG_2017, REG_2019])
    out = group_versions(reg1)
    assert [g.version for g in out] == [1, 2, 3]


def test_group_version_with_none():
    reg1 = number_regulations([REG_NONE])
    out = group_versions(reg1)
    assert len(out) == 0


JA_A = replace(
    _reg("JA-121", date(2020, 1, 1), source_system="Disputes Ops Library"), version=1
)
JA_B = replace(
    _reg("JA-121", date(2021, 1, 1), source_system="Disputes Ops Library"), version=1
)


def test_group_version_with_same_version():
    reg1 = number_regulations([JA_B, JA_A])
    out = group_versions(reg1)
    assert len(out) == 1


def test_group_version_with_same_version_total_files():
    reg1 = number_regulations([JA_B, JA_A])
    out = group_versions(reg1)
    assert len(out[0].files) == 2


def test_group_version_with_same_version_small_path():
    reg1 = number_regulations([JA_B, JA_A])
    out = group_versions(reg1)
    assert out[0].content_file == JA_A.file


def test_group_version_with_same_version_valid_from():
    reg1 = number_regulations([JA_B, JA_A])
    out = group_versions(reg1)
    assert out[0].valid_from == date(2020, 1, 1)


def test_group_skips_unofficial():
    unofficial = replace(JA_A, file=replace(JA_A.file, is_official=False))
    assert group_versions([unofficial]) == []


def test_group_copies_owner_and_title():
    rec = replace(JA_A, owner="Luis Carvajal", title="Job Aid")
    out = group_versions([rec])
    assert out[0].owner == "Luis Carvajal"
    assert out[0].title == "Job Aid"


@pytest.fixture(scope="module")
def all_versions(final_records, ecfr_records):
    return group_versions(number_regulations(final_records + ecfr_records))


def test_corpus_version_count(all_versions):
    assert len(all_versions) == 486


def test_only_ja_121_has_two_files(all_versions):
    multi = [(v.doc_id, v.version) for v in all_versions if len(v.files) > 1]
    assert multi == [("JA-121", 1)]


def test_shared_drive_copy_skipped(all_versions):
    pol = next(v for v in all_versions if v.doc_id == "POL-001" and v.version == 3)
    assert len(pol.files) == 1


def _ver(
    doc_id: str, version: int, valid_from: date | None, replaces: str | None = None
) -> VersionRecord:
    file = FileRecord(
        root=Path("data/corpus"),
        path=Path(f"{doc_id}/v{version}.docx"),
        sha256="x",
        source_system="Disputes Ops Library",
        is_official=True,
    )
    return VersionRecord(
        doc_id=doc_id,
        version=version,
        valid_from=valid_from,
        owner=None,
        title=None,
        files=[file],
        replaces=replaces,
        content_file=file,
    )


V1 = _ver("POL-001", 1, date(2019, 1, 1))
V2 = _ver("POL-001", 2, date(2021, 6, 1))
V3 = _ver("POL-001", 3, date(2023, 3, 15))


def test_valid_to_chains_versions():
    out = add_valid_to([V3, V1, V2])  # given out of order
    by_version = {v.version: v.valid_to for v in out}
    assert by_version == {1: date(2021, 6, 1), 2: date(2023, 3, 15), 3: None}


def test_valid_to_single_version_stays_none():
    out = add_valid_to([V1])
    assert len(out) == 1
    assert out[0].valid_to is None


def test_valid_to_next_without_date_stays_none():
    no_date = _ver("POL-001", 2, None)
    out = add_valid_to([V1, no_date])
    assert next(v for v in out if v.version == 1).valid_to is None


def test_valid_to_does_not_cross_docs():
    other = _ver("DOP-210", 1, date(2020, 1, 1))
    out = add_valid_to([V1, other])
    assert len(out) == 2
    assert all(v.valid_to is None for v in out)


def test_valid_to_does_not_change_input():
    add_valid_to([V1, V2])
    assert V1.valid_to is None


def test_add_valid_to_links_each_version_to_the_previous_one():
    out = add_valid_to([V3, V1, V2])
    links = {v.version: v.supersedes for v in out}
    assert links == {1: None, 2: ("POL-001", 1), 3: ("POL-001", 2)}


def test_add_valid_to_keeps_an_existing_link():
    renamed_v2 = replace(V2, supersedes=("DOP-001", 4))
    out = add_valid_to([V1, renamed_v2])
    assert next(v for v in out if v.version == 2).supersedes == ("DOP-001", 4)


def test_add_valid_to_writes_each_version_once_with_link_and_date():
    out = add_valid_to([V1, V2, V3])
    assert sorted(v.version for v in out) == [1, 2, 3]
    v2 = next(v for v in out if v.version == 2)
    assert (v2.supersedes, v2.valid_to) == (("POL-001", 1), date(2023, 3, 15))


def test_add_valid_to_does_not_link_input():
    add_valid_to([V1, V2])
    assert V2.supersedes is None


def test_corpus_valid_to_counts(all_versions):
    out = add_valid_to(all_versions)
    assert len(out) == 486
    assert sum(v.valid_to is not None for v in out) == 175


def test_corpus_valid_to_after_valid_from(all_versions):
    out = add_valid_to(all_versions)
    bad = [
        (v.doc_id, v.version)
        for v in out
        if v.valid_to is not None and v.valid_to <= v.valid_from
    ]
    assert bad == []


DOP_V1 = _ver("DOP-201", 1, date(2018, 1, 1))
DOP_V2 = _ver("DOP-201", 2, date(2020, 1, 1))
SOP_V1 = _ver("CPS-SOP-201", 1, date(2023, 6, 5), replaces="DOP-201")


def _find(out: list[VersionRecord], doc_id: str, version: int) -> VersionRecord:
    return next(v for v in out if v.doc_id == doc_id and v.version == version)


def test_supersedes_points_to_latest_old_version():
    out = link_supersedes([DOP_V1, DOP_V2, SOP_V1])
    assert _find(out, "CPS-SOP-201", 1).supersedes == ("DOP-201", 2)


def test_supersedes_closes_old_version():
    out = link_supersedes([DOP_V1, DOP_V2, SOP_V1])
    assert _find(out, "DOP-201", 2).valid_to == date(2023, 6, 5)
    assert _find(out, "DOP-201", 1).valid_to is None  # only the latest is closed


def test_supersedes_only_first_version():
    sop_v2 = _ver("CPS-SOP-201", 2, date(2024, 1, 1), replaces="DOP-201")
    out = link_supersedes([DOP_V2, sop_v2])
    assert _find(out, "CPS-SOP-201", 2).supersedes is None
    assert _find(out, "DOP-201", 2).valid_to is None


def test_supersedes_missing_target_is_ignored():
    out = link_supersedes([SOP_V1])
    assert len(out) == 1
    assert out[0].supersedes is None


def test_supersedes_does_not_change_input():
    link_supersedes([DOP_V2, SOP_V1])
    assert SOP_V1.supersedes is None
    assert DOP_V2.valid_to is None


@pytest.fixture(scope="module")
def linked_versions(all_versions):
    return link_supersedes(add_valid_to(all_versions))


def test_corpus_linked_count(linked_versions):
    assert len(linked_versions) == 486


def test_corpus_supersedes_count(linked_versions):
    # 35 renames (CPS-SOP v1 -> DOP) + 175 same-doc links (v2 -> v1, ...)
    linked = [v for v in linked_versions if v.supersedes is not None]
    assert len(linked) == 210
    renames = [v for v in linked if v.supersedes[0] != v.doc_id]
    assert len(renames) == 35
    assert all(v.doc_id.startswith("CPS-SOP-") and v.version == 1 for v in renames)


def test_corpus_only_versions_without_an_earlier_one_stay_unlinked(linked_versions):
    # the earlier versions of these two spreadsheets are not in the corpus
    unlinked = {
        (v.doc_id, v.version)
        for v in linked_versions
        if v.version > 1 and v.supersedes is None
    }
    assert unlinked == {("XLS-APPROVAL", 2), ("XLS-ESC-v4", 4)}


def test_corpus_cps_sop_201(linked_versions):
    assert _find(linked_versions, "CPS-SOP-201", 1).supersedes == ("DOP-201", 2)
    assert _find(linked_versions, "DOP-201", 2).valid_to == date(2023, 6, 5)


def test_corpus_v2_supersedes_its_own_v1(linked_versions):
    # the "Replaces DOP-211" header on v2 does not create a second rename link
    assert _find(linked_versions, "CPS-SOP-211", 2).supersedes == ("CPS-SOP-211", 1)
    assert _find(linked_versions, "CPS-SOP-219", 2).supersedes == ("CPS-SOP-219", 1)


def test_corpus_valid_to_counts_after_link(linked_versions):
    assert sum(v.valid_to is not None for v in linked_versions) == 210
    assert sum(v.valid_to is None for v in linked_versions) == 276
