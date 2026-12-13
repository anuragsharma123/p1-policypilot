"""Load one baseline run into SQLite: documents, files, versions, links,
chunks with embeddings, the run row and its recon log. Also reused by M5.
"""

from datetime import date
from uuid import uuid4

from policypilot.embedding.embedding import embed_chunks
from policypilot.ingest.body import read_body
from policypilot.ingest.chunk import chunk_blocks
from policypilot.ingest.link import get_doc_type_from_id
from policypilot.model import FileRecord, ReconEntry, VersionRecord


def load(
    conn, files: list[FileRecord], versions: list[VersionRecord], logs: list[ReconEntry]
):
    """Write one baseline run into the DB, then commit once (all or nothing).

    Order matters because the tables reference each other:
    document -> physical_file (version_id NULL) -> versions (supersedes NULL)
    -> fill physical_file.version_id -> fill supersedes -> chunks
    -> runs + recon_log.
    """

    file_ids: dict[str, str] = {}
    for file in files:
        file_ids[str(file.path)] = str(uuid4())

    version_ids: dict[tuple[str, int], str] = {}
    for version in versions:
        version_ids[(version.doc_id, version.version)] = str(uuid4())

    document_load(conn, versions)
    physical_file_load(conn, files, file_ids)
    versions_load(conn, versions, version_ids, file_ids)
    update_version_in_physical(conn, versions, version_ids, file_ids)
    update_supersede_versions(conn, versions, version_ids)
    load_chunks(conn, versions, version_ids)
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
    """Insert one document row per doc_id; title comes from the latest version."""
    document: dict[str, tuple[str, str, str]] = {}
    for version in sorted(versions, key=lambda v: v.version):
        doc_type = get_doc_type_from_id(version.doc_id)
        document[version.doc_id] = (version.doc_id, version.title, doc_type)

    conn.executemany(
        "INSERT INTO document (doc_id, title, type) VALUES (?, ?, ?)",
        document.values(),
    )


def physical_file_load(conn, files: list[FileRecord], file_ids: dict[str, str]):
    """Insert every file; version_id is left NULL and filled in later."""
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


def iso(d: date | None) -> str | None:
    """Return the date as 'YYYY-MM-DD' text, or None."""
    return d.isoformat() if d is not None else None


def versions_load(
    conn,
    versions: list[VersionRecord],
    version_ids: dict[tuple[str, int], str],
    file_ids: dict[str, str],
):
    """Insert every version; supersedes_version_id is left NULL and filled in later."""
    versions_rows: list[tuple[str, str, str, str, bool]] = []
    for v in versions:
        valid_from = iso(v.valid_from)
        valid_to = iso(v.valid_to)
        versions_rows.append(
            (
                version_ids[(v.doc_id, v.version)],
                v.doc_id,
                v.version,
                valid_from,
                valid_to,
                v.owner,
                file_ids[str(v.content_file.path)],
            )
        )

    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from,valid_to, owner, content_file_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        versions_rows,
    )


def update_version_in_physical(
    conn,
    versions: list[VersionRecord],
    version_ids: dict[tuple[str, int], str],
    file_ids: dict[str, str],
):
    """Fill physical_file.version_id for every file that belongs to a version."""
    versions_rows: list[tuple[int, int]] = []
    for v in versions:
        for f in v.files:
            version_id, file_id = (
                version_ids[(v.doc_id, v.version)],
                file_ids[str(f.path)],
            )
            versions_rows.append((version_id, file_id))

    conn.executemany(
        "UPDATE physical_file SET version_id = ? WHERE file_id = ?",
        versions_rows,
    )


def update_supersede_versions(
    conn, versions: list[VersionRecord], version_ids: dict[tuple[str, int], str]
):
    """Fill versions.supersedes_version_id (new version -> the old one it replaces)."""
    supersede_list: list[tuple[str, str]] = []
    for v in versions:
        if v.supersedes is not None:
            old_version_id, new_version_id = (
                version_ids[v.supersedes],
                version_ids[(v.doc_id, v.version)],
            )
            supersede_list.append((old_version_id, new_version_id))

    conn.executemany(
        "UPDATE versions SET supersedes_version_id = ? WHERE version_id = ?",
        supersede_list,
    )


def load_chunks(
    conn, versions: list[VersionRecord], version_ids: dict[tuple[str, int], str]
):
    """Read each version's content file, chunk it and insert the chunks.

    chunk_id is filled by SQLite; version_id comes from version_ids by
    (doc_id, version). Versions with no body text get no chunks.
    """
    chunk_rows: list[tuple[str, int, str, str]] = []
    for v in versions:
        blocks = read_body(v.content_file)
        chunks = chunk_blocks(blocks, (v.doc_id, v.version))
        vectors = embed_chunks([chunk.heading + "\n" + chunk.text for chunk in chunks])
        for chunk, vec in zip(chunks, vectors):
            chunk_rows.append(
                (
                    version_ids[chunk.version_key],
                    chunk.seq,
                    chunk.heading,
                    chunk.text,
                    vec,
                )
            )
    conn.executemany(
        "INSERT INTO chunks (version_id, seq, heading, text, embedding) VALUES (?, ?, ?, ?, ?)",
        chunk_rows,
    )
