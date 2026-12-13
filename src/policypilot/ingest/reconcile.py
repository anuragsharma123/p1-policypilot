"""Reconcile each file with its registry row: header wins, registry fills gaps,
defaults and disagreements are logged (Design_Notes rule 1).
"""

import csv
from dataclasses import replace
from pathlib import Path

from policypilot.ingest.normalize import parse_date, parse_version
from policypilot.model import NormalizedRecord, ReconEntry


def load_registry(registry_path: Path) -> dict[str, dict[str, str]]:
    """Load the DMS registry CSV into a dict keyed by file path.

    When a path appears twice, the row with the higher version is kept.
    """
    if not registry_path.exists():
        raise FileNotFoundError(f"Registry file not found: {registry_path}")
    registry: dict[str, dict[str, str]] = {}
    with open(registry_path, newline="") as f:
        for row in csv.DictReader(f):
            path_key = row["path"]
            if path_key not in registry:
                registry[path_key] = row
            else:
                old_record = registry.get(path_key)
                new_version = parse_version(row.get("version"))
                old_version = parse_version(old_record.get("version"))
                if (
                    old_version is not None
                    and new_version is not None
                    and (new_version > old_version)
                ):
                    registry[path_key] = row

    return registry


def _pick(
    path: Path, field: str, header_value: object, registry_value: object
) -> tuple[object, ReconEntry | None]:
    # Header wins; registry fills gaps; disagreement is logged.
    """Choose between a header value and a registry value.

    Header wins, registry fills gaps; returns a 'disagree' entry when both
    are present and differ.
    """
    if header_value is not None and registry_value is not None:
        entry = None
        if header_value != registry_value:
            entry = ReconEntry(
                path=path,
                field=field,
                header_value=str(header_value),
                registry_value=str(registry_value),
                chosen=str(header_value),
                reason="disagree",
            )
        return header_value, entry
    if header_value is not None:
        return header_value, None
    return registry_value, None


def _owner_name(owner: str | None) -> str | None:
    """Keep only the owner's name, the text before the first comma."""
    if owner is None:
        return None
    return owner.split(",")[0].strip()


def reconcile(
    nrec: NormalizedRecord, row: dict[str, str] | None
) -> tuple[NormalizedRecord, list[ReconEntry]]:
    """Merge one normalized record with its registry row and log every decision.

    Rules: header wins; registry fills gaps; disagreements are logged;
    no doc_id and no date -> file only (single 'file_only' entry);
    missing version defaults to 1, except eCFR (numbered later).
    """
    row = row or {}
    path = nrec.file.path
    entries: list[ReconEntry] = []

    doc_id, entry = _pick(path, "doc_id", nrec.doc_id, row.get("doc_id") or None)
    if entry:
        entries.append(entry)

    valid_from, entry = _pick(
        path, "valid_from", nrec.valid_from, parse_date(row.get("effective_date", ""))
    )
    if entry:
        entries.append(entry)

    if doc_id is None and valid_from is None:
        entries = [
            ReconEntry(
                path=path,
                field="record",
                header_value=None,
                registry_value=None,
                chosen=None,
                reason="file_only",
            )
        ]
        return replace(nrec, doc_id=None, version=None, valid_from=None), entries

    if valid_from is None:
        entries.append(
            ReconEntry(
                path=path,
                field="valid_from",
                header_value=None,
                registry_value=None,
                chosen=None,
                reason="missing",
            )
        )

    version, entry = _pick(
        path, "version", nrec.version, parse_version(row.get("version", ""))
    )
    if entry:
        entries.append(entry)
    if version is None and nrec.file.source_system != "eCFR":
        version = 1
        entries.append(
            ReconEntry(
                path=path,
                field="version",
                header_value=None,
                registry_value=None,
                chosen="1",
                reason="default",
            )
        )

    header_owner = _owner_name(nrec.owner)
    owner, entry = _pick(path, "owner", header_owner, row.get("owner") or None)
    if entry:
        entry.header_value = nrec.owner
        entries.append(entry)

    title, entry = _pick(path, "title", nrec.title, row.get("title") or None)
    if entry:
        entries.append(entry)

    final = replace(
        nrec,
        doc_id=doc_id,
        version=version,
        valid_from=valid_from,
        owner=owner,
        title=title,
    )
    return final, entries
