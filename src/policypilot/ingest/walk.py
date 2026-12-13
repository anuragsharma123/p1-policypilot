"""Walk a data root: one FileRecord per file with its sha256, source system and
official flag from the path; unknown folders are quarantined (rule 7).
"""

import hashlib
from pathlib import Path

from policypilot.model import FileRecord

SOURCE_SYSTEM: dict[str, tuple[str, bool]] = {
    "policy-portal": ("PolicyHub", True),
    "sharepoint/Disputes Ops Library": ("Disputes Ops Library", True),
    "sharepoint/Consumer Compliance Committee": ("Consumer Compliance Committee", True),
    "wiki/OpsWiki": ("OpsWiki", True),
    "email": (
        "Exchange archive",
        True,
    ),  # TODO: decide whether email is "official"; rule 9 only names the shared drive as unofficial
    "shared-drive": ("Shared drive", False),  # rule 9
    "regulations": ("eCFR", True),  # under data/real
}


def classify(rel_ref: Path) -> tuple[str, bool] | None:
    """Map a relative path to (source_system, is_official) by longest prefix.

    Returns None when no prefix in SOURCE_SYSTEM matches (path is quarantined).
    """
    parts = rel_ref.parts
    for n in range(len(parts) - 1, 0, -1):
        key = "/".join(parts[:n])
        if key in SOURCE_SYSTEM:
            return SOURCE_SYSTEM[key]
    return None


def walk(root: Path) -> tuple[list[FileRecord], list[Path]]:
    """Walk a data root and build a FileRecord for every file.

    Hidden files are skipped. Files whose path cannot be classified are
    returned separately as quarantine (relative paths).
    """
    quarantine: list[Path] = []
    mapped_list: list[FileRecord] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel_ref = path.relative_to(root)
        classified = classify(rel_ref)
        if classified is None:
            quarantine.append(rel_ref)
        else:
            hash256 = hashlib.sha256(path.read_bytes()).hexdigest()
            source_name, official = classified
            newfile = FileRecord(
                root=root,
                path=rel_ref,
                sha256=hash256,
                source_system=source_name,
                is_official=official,
            )
            mapped_list.append(newfile)
    return (mapped_list, quarantine)
