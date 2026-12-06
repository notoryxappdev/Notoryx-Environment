from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Measurement
from notoryx_environment.storage import MeasurementStore


def test_history_filters_sensor_metric_and_inclusive_time_bounds(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    older = Measurement("s1", "temperature", 10, "C", "2026-12-05T19:00:00Z")
    newer = Measurement("s1", "humidity", 50, "%", "2026-12-05T20:00:00Z")
    latest = Measurement("s1", "temperature", 12, "C", "2026-12-05T21:00:00Z")
    store.save(older)
    store.save(newer)
    store.save(latest)
    result = store.list_measurements(
        sensor_id="s1", metric="temperature",
        start=datetime(2026, 12, 5, 19, tzinfo=timezone.utc),
        end=datetime(2026, 12, 5, 21, tzinfo=timezone.utc),
    )
    assert result == [latest, older]


def test_history_compares_instants_across_offsets(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    reading = Measurement("s1", "temperature", 10, "C", "2026-12-05T15:00:00-05:00")
    store.save(reading)
    result = store.list_measurements(
        start=datetime(2026, 12, 5, 20, tzinfo=timezone.utc),
        end=datetime(2026, 12, 5, 20, tzinfo=timezone.utc),
    )
    assert result == [reading]


@pytest.mark.parametrize("bound", [datetime(2026, 12, 5, 20), None])
def test_history_rejects_naive_bounds(tmp_path, bound):
    if bound is None:
        return
    store = MeasurementStore(tmp_path / "history.sqlite3")
    with pytest.raises(ValueError, match="timezone"):
        store.list_measurements(start=bound)


def test_history_rejects_reversed_bounds(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    with pytest.raises(ValueError, match="start"):
        store.list_measurements(
            start=datetime(2026, 12, 6, tzinfo=timezone.utc),
            end=datetime(2026, 12, 5, tzinfo=timezone.utc),
        )
