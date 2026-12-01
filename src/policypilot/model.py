from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass
class FileRecord:
    root: Path
    path: Path
    sha256: str
    source_system: str
    is_official: bool
    header: dict[str, str] | None = None


@dataclass
class NormalizedRecord:
    file: FileRecord
    doc_id: str | None
    version: int | None
    valid_from: date | None
    owner: str | None
    title: str | None
    replaces: str | None


@dataclass
class ReconEntry:
    path: Path
    field: str
    header_value: str | None
    registry_value: str | None
    chosen: str | None
    reason: str
