"""Create (or open) the SQLite DB from schema.sql."""

import sqlite3
from pathlib import Path


def create_db(db_path: Path) -> sqlite3.Connection:
    """Open (or create) the SQLite DB, turn on foreign keys and apply schema.sql."""
    schema_path: Path = Path(Path(__file__).parent / "schema.sql")
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
    return conn
