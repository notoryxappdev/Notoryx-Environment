from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.storage import MeasurementStore


def test_quality_counts_all_states_and_sensor_metric_filters(tmp_path):
    store = MeasurementStore(tmp_path / "quality.sqlite3")
    store.save(Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z", Quality.VALID))
    store.save(Measurement("s1", "temperature", 21, "C", "2026-12-06T11:00:00Z", Quality.STALE))
    store.save(Measurement("s1", "humidity", 50, "%", "2026-12-06T11:30:00Z", Quality.VALID))
    store.save(Measurement("s2", "temperature", 22, "C", "2026-12-06T11:45:00Z", Quality.SENSOR_FAULT))
    assert store.quality_counts() == {
        "sensor-fault": 1, "stale": 1, "valid": 2
    }
    assert store.quality_counts(sensor_id="s1", metric="temperature") == {
        "stale": 1, "valid": 1
    }


def test_quality_counts_uses_inclusive_timezone_aware_bounds(tmp_path):
    store = MeasurementStore(tmp_path / "quality.sqlite3")
    store.save(Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z", Quality.VALID))
    store.save(Measurement("s1", "temperature", 21, "C", "2026-12-06T06:00:00-04:00", Quality.STALE))
    store.save(Measurement("s1", "temperature", 22, "C", "2026-12-06T12:00:00Z", Quality.OUT_OF_RANGE))
    counts = store.quality_counts(
        start=datetime(2026, 12, 6, 10, tzinfo=timezone.utc),
        end=datetime(2026, 12, 6, 10, tzinfo=timezone.utc),
    )
    assert counts == {"stale": 1, "valid": 1}


def test_quality_counts_rejects_naive_or_reversed_bounds(tmp_path):
    store = MeasurementStore(tmp_path / "quality.sqlite3")
    with pytest.raises(ValueError, match="timezone"):
        store.quality_counts(start=datetime(2026, 12, 6))
    with pytest.raises(ValueError, match="start"):
        store.quality_counts(
            start=datetime(2026, 12, 7, tzinfo=timezone.utc),
            end=datetime(2026, 12, 6, tzinfo=timezone.utc),
        )
