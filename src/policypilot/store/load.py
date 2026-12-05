from datetime import date
from uuid import uuid4

from policypilot.ingest.link import get_doc_type_from_id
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

    document_load(conn, versions)
    physical_file_load(conn, files, file_ids)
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


def document_load(conn, versions: list[VersionRecord]):
    document: dict[str, tuple[str, str, str]] = {}
    for version in sorted(versions, key=lambda v: v.version):
        doc_type = get_doc_type_from_id(version.doc_id)
        document[version.doc_id] = (version.doc_id, version.title, doc_type)

    conn.executemany(
        "INSERT INTO document (doc_id, title, type) VALUES (?, ?, ?)",
        document.values(),
    )


def physical_file_load(conn, files: list[FileRecord], file_ids: dict[str, str]):
    physical_files: list[tuple[str, str, str, str, bool]] = []
    for file in files:
        file_id = file_ids[str(file.path)]
        physical_files.append(
            (
                file_id,
                str(file.path),
                file.sha256,
                file.source_system,
                file.is_official,
            )
        )

    conn.executemany(
        "INSERT INTO physical_file (file_id, file_path, sha256, source_system,"
        " is_official) VALUES (?, ?, ?, ?, ?)",
        physical_files,
    )
