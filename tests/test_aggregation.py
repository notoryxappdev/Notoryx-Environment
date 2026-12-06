import pytest

from notoryx_environment.aggregation import summarize_measurements
from notoryx_environment.models import Measurement, Quality


def reading(value, quality=Quality.VALID, sensor="s1", metric="temperature", unit="C"):
    return Measurement(sensor, metric, value, unit, "2026-12-06T00:00:00Z", quality)


def test_summary_calculates_count_min_max_mean_and_median():
    result = summarize_measurements([reading(1), reading(2), reading(9)])
    assert result.count == 3
    assert result.minimum == 1
    assert result.maximum == 9
    assert result.mean == pytest.approx(4)
    assert result.median == 2


def test_summary_excludes_non_valid_quality():
    result = summarize_measurements([
        reading(10), reading(100, Quality.STALE), reading(20, Quality.OUT_OF_RANGE)
    ])
    assert result.count == 1
    assert result.mean == 10


def test_empty_or_all_invalid_returns_none():
    assert summarize_measurements([]) is None
    assert summarize_measurements([reading(1, Quality.SENSOR_FAULT)]) is None


def test_mixed_series_are_rejected():
    with pytest.raises(ValueError, match="share"):
        summarize_measurements([reading(1), reading(2, sensor="s2")])
