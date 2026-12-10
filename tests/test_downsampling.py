from datetime import timedelta

import pytest

from notoryx_environment.downsampling import downsample_measurements
from notoryx_environment.models import Measurement, Quality


def test_downsampling_uses_epoch_aligned_buckets_and_series_keys():
    items = [
        Measurement("s1", "temperature", 10, "C", "2026-12-06T10:00:00Z"),
        Measurement("s1", "temperature", 20, "C", "2026-12-06T10:04:00Z"),
        Measurement("s1", "temperature", 30, "C", "2026-12-06T10:06:00Z"),
        Measurement("s2", "temperature", 40, "C", "2026-12-06T10:04:00Z"),
    ]
    buckets = downsample_measurements(items, interval=timedelta(minutes=5))
    assert len(buckets) == 3
    s1 = [bucket for bucket in buckets if bucket.summary.sensor_id == "s1"]
    assert [bucket.summary.count for bucket in s1] == [2, 1]
    assert s1[0].summary.mean == 15
    assert s1[0].bucket_end - s1[0].bucket_start == timedelta(minutes=5)


def test_downsampling_excludes_non_valid_and_empty_buckets():
    items = [
        Measurement("s1", "temperature", 10, "C", "2026-12-06T10:00:00Z", Quality.STALE),
        Measurement("s1", "temperature", 20, "C", "2026-12-06T10:01:00Z", Quality.VALID),
    ]
    buckets = downsample_measurements(items, interval=timedelta(minutes=5))
    assert len(buckets) == 1
    assert buckets[0].summary.count == 1
    assert buckets[0].summary.mean == 20


def test_downsampling_validates_interval_and_timestamps():
    with pytest.raises(ValueError, match="positive"):
        downsample_measurements([], interval=timedelta(0))
    with pytest.raises(ValueError, match="timezone"):
        downsample_measurements(
            [Measurement("s1", "temperature", 1, "C", "2026-12-06T10:00:00")],
            interval=timedelta(minutes=5),
        )
