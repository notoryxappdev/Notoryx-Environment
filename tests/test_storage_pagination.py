from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Measurement
from notoryx_environment.storage import MeasurementCursor, MeasurementStore


def _reading(value, timestamp):
    return Measurement("sensor-1", "temperature", value, "C", timestamp)


def test_keyset_pages_cover_history_without_duplicates(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    readings = [
        _reading(1, "2026-12-06T10:00:00Z"),
        _reading(2, "2026-12-06T10:00:00Z"),
        _reading(3, "2026-12-06T10:00:00Z"),
        _reading(4, "2026-12-06T09:00:00Z"),
        _reading(5, "2026-12-06T08:00:00Z"),
    ]
    for reading in readings:
        store.save(reading)
    expected = store.list_measurements(limit=20)
    actual = []
    cursor = None
    while True:
        page = store.page_measurements(limit=2, cursor=cursor)
        actual.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert actual == expected
    assert len(actual) == len(set(actual))


def test_keyset_pagination_applies_sensor_and_metric_filters(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    store.save(Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z"))
    store.save(Measurement("s1", "humidity", 50, "%", "2026-12-06T10:01:00Z"))
    store.save(Measurement("s2", "temperature", 22, "C", "2026-12-06T10:02:00Z"))
    page = store.page_measurements(limit=10, sensor_id="s1", metric="temperature")
    assert len(page.items) == 1
    assert page.items[0].sensor_id == "s1"
    assert page.items[0].metric == "temperature"
    assert page.next_cursor is None


def test_keyset_pagination_validates_limit_and_cursor(tmp_path):
    store = MeasurementStore(tmp_path / "history.sqlite3")
    with pytest.raises(ValueError, match="limit"):
        store.page_measurements(limit=0)
    with pytest.raises(ValueError, match="row_id"):
        store.page_measurements(cursor=MeasurementCursor("2026-12-06T10:00:00Z", 0))
    with pytest.raises(ValueError, match="timezone"):
        store.page_measurements(cursor=MeasurementCursor("2026-12-06T10:00:00", 1))
