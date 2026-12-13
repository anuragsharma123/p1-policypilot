"""Turn normalized records into versions: doc type from the doc_id prefix,
regulation numbering, grouping files per (doc_id, version), valid_to from the
next version, and supersedes links for renamed documents (DOP -> CPS-SOP).
"""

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
    """Return the document type for a doc_id from its prefix (longest match first), or None."""
    d = doc_id.strip()
    return next((PREFIX_TYPE[p] for p in _ORDER if d.startswith(p + "-")), None)


def number_regulations(records: list[NormalizedRecord]) -> list[NormalizedRecord]:
    """Number eCFR regulation versions 1, 2, 3... by valid_from, per doc_id.

    Non-regulation records and regulations without a doc_id pass through unchanged.
    """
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
    """Group official records with a doc_id into one VersionRecord per (doc_id, version).

    Files are sorted by path; the first is the content file and supplies the
    metadata. Records without a doc_id and shared-drive copies stay files only.
    """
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
    """Set each version's valid_to to the next version's valid_from (per doc_id).

    It also links each version to the previous one (supersedes), unless a link
    is already set (e.g. a rename). The latest version of each doc keeps
    valid_to=None. Input is not modified.
    """
    new_records: list[VersionRecord] = []
    groups: dict[str, list[VersionRecord]] = {}
    for record in records:
        groups.setdefault(record.doc_id, []).append(record)
    for group in groups.values():
        sorted_group = sorted(group, key=lambda r: r.version)
        for i in range(1, len(sorted_group)):
            prev, current = sorted_group[i - 1], sorted_group[i]
            if current.supersedes is None:
                sorted_group[i] = replace(
                    current, supersedes=(prev.doc_id, prev.version)
                )
        for prev, current in pairwise(sorted_group):
            new_records.append(replace(prev, valid_to=current.valid_from))
        new_records.append(sorted_group[-1])
    return new_records


def link_supersedes(records: list[VersionRecord]) -> list[VersionRecord]:
    """Link each first CPS-SOP version to the latest version of the doc it replaces.

    Sets supersedes=(old doc_id, old version) on the new version and closes the
    old version: its valid_to becomes the new version's valid_from.
    """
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
