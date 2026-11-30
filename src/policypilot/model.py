from dataclasses import dataclass
from pathlib import Path


@dataclass
class FileRecord:
    root: Path
    path: Path
    sha256: str
    source_system: str
    is_official: bool
    header: dict[str, str] | None = None
