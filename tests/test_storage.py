import pytest

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.storage import MeasurementStore


def test_store_round_trips_measurements(tmp_path):
    store = MeasurementStore(tmp_path / "data" / "environment.sqlite3")
    reading = Measurement("sensor-1", "temperature", 21.5, "C", "2026-12-05T20:00:00Z", Quality.VALID, "cal-1")

    row_id = store.save(reading)

    assert row_id > 0
    assert store.latest("sensor-1", "temperature") == reading
    assert store.list_measurements(sensor_id="sensor-1") == [reading]


def test_store_returns_none_for_unknown_sensor(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    assert store.latest("missing", "temperature") is None


def test_store_validates_query_limit(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    with pytest.raises(ValueError, match="limit"):
        store.list_measurements(limit=0)


def test_store_rejects_ephemeral_memory_database():
    with pytest.raises(ValueError, match="file-backed"):
        MeasurementStore(":memory:")
