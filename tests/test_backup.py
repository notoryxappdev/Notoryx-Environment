import sqlite3

import pytest

from notoryx_environment.backup import backup_database
from notoryx_environment.storage import MeasurementStore
from notoryx_environment.models import Measurement


def test_backup_contains_consistent_measurement_data(tmp_path):
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "backups" / "snapshot.sqlite3"
    store = MeasurementStore(source)
    reading = Measurement("s1", "temperature", 19.5, "C", "2026-12-06T00:00:00Z")
    store.save(reading)

    result = backup_database(source, destination)

    assert result == destination.resolve()
    with sqlite3.connect(destination) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        row = connection.execute(
            "SELECT sensor_id, metric, value FROM measurements"
        ).fetchone()
    assert row == ("s1", "temperature", 19.5)


def test_backup_requires_existing_distinct_source(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(FileNotFoundError):
        backup_database(missing, tmp_path / "backup.sqlite3")
    source = tmp_path / "source.sqlite3"
    MeasurementStore(source)
    with pytest.raises(ValueError, match="differ"):
        backup_database(source, source)
