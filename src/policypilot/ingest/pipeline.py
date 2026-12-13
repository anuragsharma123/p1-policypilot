"""The M1 baseline ingest in memory: walk -> headers -> normalize -> reconcile
with the registry -> link versions.
"""

from pathlib import Path

from policypilot.ingest.header import attach_headers
from policypilot.ingest.link import (
    add_valid_to,
    group_versions,
    link_supersedes,
    number_regulations,
)
from policypilot.ingest.normalize import normalize
from policypilot.ingest.reconcile import load_registry, reconcile
from policypilot.ingest.walk import walk
from policypilot.model import FileRecord, NormalizedRecord, ReconEntry, VersionRecord


def run_baseline() -> tuple[list[FileRecord], list[VersionRecord], list[ReconEntry]]:
    """Run the full M1 ingest in memory: walk, headers, normalize, reconcile, link.

    Reads data/corpus and the .md regulations under data/real.
    Returns (files, versions, recon log entries).
    """
    entries: list[NormalizedRecord] = []
    logs_list: list[ReconEntry] = []
    corpus_records, _ = walk(Path("data/corpus"))
    attach_headers(corpus_records)

    real_records, _ = walk(Path("data/real"))
    attach_headers(real_records)

    registry = load_registry(Path("data/registry/dms_export.csv"))

    for record in corpus_records:
        final, recon_log = reconcile(normalize(record), registry.get(str(record.path)))
        entries.append(final)
        logs_list.extend(recon_log)

    for record in real_records:
        if record.path.suffix == ".md":
            final, recon_log = reconcile(
                normalize(record), registry.get(str(record.path))
            )
            entries.append(final)
            logs_list.extend(recon_log)

    version_entries = link_supersedes(
        add_valid_to(group_versions(number_regulations(entries)))
    )

    return [a.file for a in entries], version_entries, logs_list
