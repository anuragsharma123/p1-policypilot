from datetime import date
from uuid import uuid4

from policypilot.model import FileRecord, ReconEntry, VersionRecord


def load(
    conn, files: list[FileRecord], versions: list[VersionRecord], logs: list[ReconEntry]
):

    file_ids: dict[str, str] = {}
    for file in files:
        file_ids[str(file.path)] = str(uuid4())

    version_ids: dict[tuple[str, int], str] = {}
    for version in versions:
        version_ids[(version.doc_id, version.version)] = str(uuid4())

    cur = conn.execute(
        "INSERT INTO runs (started_at, kind) VALUES (?, ?)",
        (date.today().isoformat(), "baseline"),
    )
    lat_run_id = cur.lastrowid

    log_rows = [
        (
            lat_run_id,
            "reconcile",
            str(e.path),
            e.field,
            e.header_value,
            e.registry_value,
            e.chosen,
            e.reason,
        )
        for e in logs
    ]
    conn.executemany(
        "INSERT INTO recon_log (run_id, step, path, field, header_value,"
        " registry_value, chosen, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        log_rows,
    )
    conn.commit()
