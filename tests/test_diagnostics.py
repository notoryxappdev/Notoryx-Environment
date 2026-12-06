import sqlite3

import pytest

from notoryx_environment.diagnostics import inspect_database
from notoryx_environment.storage import MeasurementStore


def test_inspect_initialized_database(tmp_path):
    path = tmp_path / "environment.sqlite3"
    store = MeasurementStore(path)
    before = path.read_bytes()
    result = inspect_database(path)
    assert result.integrity_ok
    assert result.integrity_messages == ("ok",)
    assert result.measurements_table_exists
    assert result.measurement_count == 0
    assert path.read_bytes() == before


def test_inspect_existing_database_without_measurements(tmp_path):
    path = tmp_path / "other.sqlite3"
    sqlite3.connect(path).close()
    result = inspect_database(path)
    assert result.integrity_ok
    assert not result.measurements_table_exists
    assert result.measurement_count is None


def test_inspect_missing_database_does_not_create_it(tmp_path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(FileNotFoundError):
        inspect_database(path)
    assert not path.exists()
