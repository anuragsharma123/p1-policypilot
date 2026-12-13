"""Dataclasses passed between the pipeline steps: files, normalized records,
versions, recon log entries, body blocks, chunks and search hits.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass
class FileRecord:
    """One file found on disk by the walk, plus its raw header once read."""

    root: Path
    path: Path
    sha256: str
    source_system: str
    is_official: bool
    header: dict[str, str] | None = None


@dataclass
class NormalizedRecord:
    """A file's header mapped onto canonical fields (doc_id, version, dates, ...)."""

    file: FileRecord
    doc_id: str | None
    version: int | None
    valid_from: date | None
    owner: str | None
    title: str | None
    replaces: str | None


@dataclass
class ReconEntry:
    """One reconcile decision for the audit log (header vs registry vs default)."""

    path: Path
    field: str
    header_value: str | None
    registry_value: str | None
    chosen: str | None
    reason: str
    event_id: str | None = None


@dataclass
class VersionRecord:
    """One version of a document, with all the official files that hold it."""

    doc_id: str
    version: int
    valid_from: date | None
    owner: str | None
    title: str | None
    files: list[FileRecord]
    content_file: FileRecord
    replaces: str | None
    valid_to: date | None = None
    supersedes: tuple[str, int] | None = None


@dataclass
class Block:
    """One piece of a document's body text, in reading order.

    kind is "heading", "para", "list_item" or "table_row". level is the heading
    depth (1 = title, 2-4 = sections) and 0 for everything else. text is kept as
    written in the source, so quotes can be matched word for word.
    """

    kind: str
    text: str
    level: int = 0


@dataclass
class Chunk:
    """A piece of one version's text that is searched and cited.

    text is the original blocks joined with newlines (unchanged, for exact
    quotes); heading is the full heading path above it ("Title > Section >
    Sub", '' when the file has no headings), also put in front of the text
    when embedding; seq is its position within the version.
    """

    text: str
    heading: str
    seq: int
    version_key: tuple[str, int]  # (doc_id, version)


@dataclass
class Hit:
    """One search result: a chunk, the version it belongs to, and its score.

    (doc_id, version) is what a citation names; score is the cosine
    similarity to the question (higher is closer).
    """

    doc_id: str
    version: int
    heading: str
    seq: int
    text: str
    score: float
