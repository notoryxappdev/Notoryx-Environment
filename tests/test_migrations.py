import sqlite3

import pytest

from notoryx_environment.migrations import apply_migrations


def test_fresh_database_migrates_and_is_idempotent(tmp_path):
    connection = sqlite3.connect(tmp_path / "fresh.sqlite3")
    assert apply_migrations(connection) == 2
    assert apply_migrations(connection) == 2
    versions = connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    assert versions == [(1,), (2,)]
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "measurements" in tables
    connection.close()


def test_adopts_legacy_measurements_table_without_data_loss(tmp_path):
    connection = sqlite3.connect(tmp_path / "legacy.sqlite3")
    connection.execute(
        """CREATE TABLE measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL,
            unit TEXT NOT NULL, observed_at TEXT NOT NULL, quality TEXT NOT NULL,
            calibration_id TEXT
        )"""
    )
    connection.execute(
        "INSERT INTO measurements (sensor_id, metric, value, unit, observed_at, quality) "
        "VALUES ('s1', 'temperature', 21, 'C', '2026-01-01T00:00:00Z', 'valid')"
    )
    connection.commit()
    assert apply_migrations(connection) == 2
    assert connection.execute("SELECT count(*) FROM measurements").fetchone()[0] == 1
    connection.close()


def test_refuses_newer_unknown_schema_version(tmp_path):
    connection = sqlite3.connect(tmp_path / "future.sqlite3")
    connection.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT)")
    connection.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (99, 'future')")
    with pytest.raises(RuntimeError, match="newer than supported"):
        apply_migrations(connection)
    connection.close()
