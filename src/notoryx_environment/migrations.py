"""Small, explicit, transactional SQLite schema migration runner."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable

Migration = Callable[[sqlite3.Connection], None]

def _create_measurements(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id TEXT NOT NULL,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            quality TEXT NOT NULL,
            calibration_id TEXT
        )"""
    )

def _add_measurement_index(connection: sqlite3.Connection) -> None:
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_measurements_sensor_metric_time "
        "ON measurements(sensor_id, metric, observed_at DESC)"
    )

MIGRATIONS: tuple[Migration, ...] = (_create_measurements, _add_measurement_index)

def apply_migrations(connection: sqlite3.Connection) -> int:
    """Apply pending migrations atomically and return the resulting schema version.

    The caller owns the connection and transaction boundary. Existing databases
    containing the legacy measurements table are adopted safely by migration 1.
    """
    connection.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    rows = connection.execute("SELECT version FROM schema_migrations").fetchall()
    current = max((int(row[0]) for row in rows), default=0)
    if current > len(MIGRATIONS):
        raise RuntimeError(
            f"database schema version {current} is newer than supported version {len(MIGRATIONS)}"
        )
    for version in range(current + 1, len(MIGRATIONS) + 1):
        MIGRATIONS[version - 1](connection)
        connection.execute(
            "INSERT INTO schema_migrations (version) VALUES (?)", (version,)
        )
    return len(MIGRATIONS)
