"""Read-only health inspection for ENVIRONMENT SQLite databases."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote


@dataclass(frozen=True)
class DatabaseDiagnostics:
    integrity_ok: bool
    integrity_messages: tuple[str, ...]
    measurements_table_exists: bool
    measurement_count: int | None


def inspect_database(database: str | Path) -> DatabaseDiagnostics:
    """Inspect a database without creating files or modifying its contents."""
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    uri = f"file:{quote(path.as_posix(), safe='/')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        messages = tuple(str(row[0]) for row in connection.execute("PRAGMA quick_check"))
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='measurements'"
        ).fetchone() is not None
        count = None
        if exists:
            count = int(connection.execute("SELECT COUNT(*) FROM measurements").fetchone()[0])
        return DatabaseDiagnostics(
            integrity_ok=messages == ("ok",),
            integrity_messages=messages,
            measurements_table_exists=exists,
            measurement_count=count,
        )
    finally:
        connection.close()
