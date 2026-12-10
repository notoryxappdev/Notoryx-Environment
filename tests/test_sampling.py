from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.sampling import bucket_measurements


def reading(value, timestamp, *, sensor="s1", metric="temperature", unit="C", quality=Quality.VALID):
    return Measurement(sensor, metric, value, unit, timestamp, quality)


def test_buckets_are_epoch_aligned_and_summarize_valid_values():
    result = bucket_measurements(
        [
            reading(10, "1970-01-01T00:00:01Z"),
            reading(20, "1970-01-01T00:00:59Z"),
            reading(100, "1970-01-01T00:01:00Z"),
            reading(999, "1970-01-01T00:00:30Z", quality=Quality.STALE),
        ],
        60,
    )
    assert len(result) == 2
    assert result[0].count == 2
    assert result[0].minimum == 10
    assert result[0].maximum == 20
    assert result[0].mean == 15
    assert result[0].start_at == datetime(1970, 1, 1, tzinfo=timezone.utc)
    assert result[1].start_at.minute == 1


def test_keeps_sensor_metric_and_unit_groups_separate():
    result = bucket_measurements(
        [
            reading(1, "2026-01-01T00:00:00Z"),
            reading(2, "2026-01-01T00:00:01Z", sensor="s2"),
            reading(3, "2026-01-01T00:00:02Z", unit="F"),
        ],
        60,
    )
    assert len(result) == 3


def test_custom_origin_and_negative_offsets_are_supported():
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = bucket_measurements([reading(4, "2025-12-31T23:59:59Z")], 60, origin=origin)
    assert result[0].start_at == datetime(2025, 12, 31, 23, 59, tzinfo=timezone.utc)


@pytest.mark.parametrize("interval", [0, -1, 1.5, True])
def test_rejects_invalid_interval(interval):
    with pytest.raises(ValueError):
        bucket_measurements([], interval)


def test_rejects_naive_origin_and_timestamp():
    with pytest.raises(ValueError, match="origin"):
        bucket_measurements([], 60, origin=datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="observed_at"):
        bucket_measurements([reading(1, "2026-01-01T00:00:00")], 60)
