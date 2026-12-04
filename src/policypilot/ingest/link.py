from dataclasses import replace
from itertools import pairwise

from policypilot.model import NormalizedRecord, VersionRecord

TYPE_TO_PREFIX: dict[str, list[str]] = {
    "policy": ["POL"],
    "procedure": ["CPS-SOP", "DOP"],
    "work_instruction": ["WI", "JA", "SCR", "FAQ"],
    "memo": ["MEMO", "OB", "EML"],
    "minutes": ["CCC-MIN"],
    "report": ["IA", "CT", "QA-RPT", "RCSA", "VDD"],
    "customer_facing": ["LTR", "TERMS"],
    "training": ["TRN", "XLS", "PAGE"],
    "law": ["REG"],
}

PREFIX_TYPE: dict[str, str] = {p: t for t, ps in TYPE_TO_PREFIX.items() for p in ps}

_ORDER = sorted(PREFIX_TYPE, key=len, reverse=True)


def get_doc_type_from_id(doc_id: str) -> str | None:
    d = doc_id.strip()
    return next((PREFIX_TYPE[p] for p in _ORDER if d.startswith(p + "-")), None)


def number_regulations(records: list[NormalizedRecord]) -> list[NormalizedRecord]:
    new_records: list[NormalizedRecord] = []
    groups: dict[str, list[NormalizedRecord]] = {}
    for record in records:
        if record.file.source_system == "eCFR" and record.doc_id is not None:
            groups.setdefault(record.doc_id, []).append(record)
        else:
            new_records.append(record)

    for group in groups.values():
        for n, record in enumerate(sorted(group, key=lambda r: r.valid_from), start=1):
            new_records.append(replace(record, version=n))

    return new_records


def group_versions(records: list[NormalizedRecord]) -> list[VersionRecord]:
    new_records: list[VersionRecord] = []
    groups: dict[tuple[str, int], list[NormalizedRecord]] = {}
    for record in records:
        if record.doc_id is not None and record.file.is_official:
            groups.setdefault((record.doc_id, record.version), []).append(record)

    for group in groups.values():
        sorted_group = sorted(group, key=lambda r: r.file.path)
        first_sorted = sorted_group[0]
        new_records.append(
            VersionRecord(
                doc_id=first_sorted.doc_id,
                version=first_sorted.version,
                valid_from=first_sorted.valid_from,
                owner=first_sorted.owner,
                title=first_sorted.title,
                replaces=first_sorted.replaces,
                files=[g.file for g in sorted_group],
                content_file=first_sorted.file,
            )
        )

    return new_records


def add_valid_to(records: list[VersionRecord]) -> list[VersionRecord]:
    new_records: list[VersionRecord] = []
    groups: dict[str, list[VersionRecord]] = {}
    for record in records:
        groups.setdefault(record.doc_id, []).append(record)
    for group in groups.values():
        sorted_group = sorted(group, key=lambda r: r.version)
        for prev, current in pairwise(sorted_group):
            new_records.append(replace(prev, valid_to=current.valid_from))
        new_records.append(sorted_group[-1])
    return new_records


def link_supersedes(records: list[VersionRecord]) -> list[VersionRecord]:
    by_key = {(rec.doc_id, rec.version): rec for rec in records}
    latest = {rec.doc_id: rec for rec in sorted(records, key=lambda r: r.version)}
    replacers = [r for r in records if r.replaces is not None and r.version == 1]
    for new in replacers:
        old = latest.get(new.replaces)
        if old is None:
            continue
        by_key[(new.doc_id, new.version)] = replace(
            new, supersedes=(old.doc_id, old.version)
        )
        by_key[(old.doc_id, old.version)] = replace(
            by_key[(old.doc_id, old.version)], valid_to=new.valid_from
        )
    return list(by_key.values())
