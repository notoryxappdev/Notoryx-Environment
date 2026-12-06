from datetime import datetime, timezone

import pytest

from notoryx_environment.freshness import mark_stale
from notoryx_environment.models import Measurement, Quality


NOW = datetime(2026, 12, 5, 21, 0, tzinfo=timezone.utc)


def reading(timestamp="2026-12-05T20:59:00Z", quality=Quality.VALID):
    return Measurement("sensor-1", "temperature", 20.0, "C", timestamp, quality)


def test_recent_reading_remains_valid():
    item = reading()
    assert mark_stale(item, 120, now=NOW) is item


def test_old_reading_is_marked_stale_without_mutating_original():
    item = reading("2026-12-05T20:50:00Z")
    result = mark_stale(item, 120, now=NOW)
    assert result.quality is Quality.STALE
    assert item.quality is Quality.VALID
    assert result.sensor_id == item.sensor_id


def test_existing_fault_quality_is_preserved():
    item = reading(quality=Quality.SENSOR_FAULT)
    assert mark_stale(item, 0, now=NOW) is item


@pytest.mark.parametrize("age", [-1, float("inf"), float("nan")])
def test_invalid_max_age_is_rejected(age):
    with pytest.raises(ValueError, match="max_age_seconds"):
        mark_stale(reading(), age, now=NOW)


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValueError, match="timezone"):
        mark_stale(reading("2026-12-05T20:59:00"), 60, now=NOW)


def test_future_timestamp_is_rejected():
    with pytest.raises(ValueError, match="future"):
        mark_stale(reading("2026-12-05T21:01:00Z"), 60, now=NOW)


def test_naive_reference_time_is_rejected():
    with pytest.raises(ValueError, match="now"):
        mark_stale(reading(), 60, now=datetime(2026, 12, 5, 21, 0))
