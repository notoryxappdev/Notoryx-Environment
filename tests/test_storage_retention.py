from datetime import datetime, timezone
import pytest
from notoryx_environment.models import Measurement, Quality
from notoryx_environment.storage import MeasurementStore

def test_prune_before_removes_only_older_matching_measurements(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(Measurement("sensor-a", "temperature", 10, "C", "2026-12-06T10:00:00Z"))
    store.save(Measurement("sensor-a", "temperature", 11, "C", "2026-12-06T11:00:00Z"))
    store.save(Measurement("sensor-b", "humidity", 50, "%", "2026-12-06T09:00:00Z"))
    removed = store.prune_before(datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc),
                                 sensor_id="sensor-a")
    assert removed == 1
    assert [m.value for m in store.list_measurements(sensor_id="sensor-a")] == [11]
    assert len(store.list_measurements(sensor_id="sensor-b")) == 1

def test_prune_before_can_filter_by_quality(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(Measurement("sensor-a", "temperature", 10, "C", "2026-12-06T10:00:00Z", Quality.STALE))
    store.save(Measurement("sensor-a", "temperature", 11, "C", "2026-12-06T10:01:00Z", Quality.VALID))
    removed = store.prune_before(datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc),
                                 quality=Quality.STALE)
    assert removed == 1
    assert len(store.list_measurements()) == 1

def test_prune_before_requires_aware_cutoff(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    with pytest.raises(ValueError, match="timezone"):
        store.prune_before(datetime(2026, 12, 6, 10, 0))

def test_naive_stored_timestamp_aborts_without_deleting(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(Measurement("sensor-a", "temperature", 10, "C", "2026-12-06T10:00:00"))
    with pytest.raises(ValueError, match="timezone"):
        store.prune_before(datetime(2026, 12, 6, 11, 0, tzinfo=timezone.utc))
    assert len(store.list_measurements()) == 1

def test_prune_before_returns_zero_when_nothing_matches(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(Measurement("sensor-a", "temperature", 10, "C", "2026-12-06T10:00:00Z"))
    assert store.prune_before(datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)) == 0
