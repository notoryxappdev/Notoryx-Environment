"""Consistent SQLite backup helpers for offline deployments."""
from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path


def backup_database(database: str | Path, destination: str | Path) -> Path:
    """Create an atomic, integrity-checked SQLite backup using SQLite's backup API.

    The destination is replaced only after the temporary backup passes
    PRAGMA integrity_check. The source database is never modified.
    """
    source = Path(database).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source == target:
        raise ValueError("backup destination must differ from source database")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with sqlite3.connect(str(source), timeout=10) as source_connection:
            with sqlite3.connect(str(temporary), timeout=10) as target_connection:
                source_connection.backup(target_connection)
                result = target_connection.execute("PRAGMA integrity_check").fetchone()
                if result is None or result[0] != "ok":
                    raise sqlite3.DatabaseError("backup integrity check failed")
        os.replace(temporary, target)
        return target
    finally:
        temporary.unlink(missing_ok=True)
