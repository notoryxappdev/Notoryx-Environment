from datetime import datetime, timezone

import pytest

from notoryx_environment.health import get_sensor_health
from notoryx_environment.models import Measurement, Quality
from notoryx_environment.storage import MeasurementStore


NOW = datetime(2026, 12, 5, 21, 0, tzinfo=timezone.utc)


def test_health_reports_missing_sensor(tmp_path):
    store = MeasurementStore(tmp_path / "health.sqlite3")
    result = get_sensor_health(store, "weather-1", "temperature", now=NOW)
    assert result.status == "missing"
    assert result.last_measurement is None
    assert result.age_seconds is None


def test_health_reports_healthy_and_stale_by_age(tmp_path):
    store = MeasurementStore(tmp_path / "health.sqlite3")
    store.save(Measurement("weather-1", "temperature", 20, "C", "2026-12-05T20:59:00Z"))
    result = get_sensor_health(store, "weather-1", "temperature", now=NOW, max_age_seconds=120)
    assert result.status == "healthy"
    assert result.age_seconds == 60
    stale = get_sensor_health(store, "weather-1", "temperature", now=NOW, max_age_seconds=30)
    assert stale.status == "stale"


@pytest.mark.parametrize(("quality", "status"), [
    (Quality.STALE, "stale"),
    (Quality.OUT_OF_RANGE, "out-of-range"),
    (Quality.SENSOR_FAULT, "sensor-fault"),
])
def test_health_preserves_measurement_quality(tmp_path, quality, status):
    store = MeasurementStore(tmp_path / "health.sqlite3")
    store.save(Measurement("sensor-1", "water_level", 2, "m", "2026-12-05T20:59:00Z", quality))
    assert get_sensor_health(store, "sensor-1", "water_level", now=NOW).status == status


def test_health_rejects_future_measurement(tmp_path):
    store = MeasurementStore(tmp_path / "health.sqlite3")
    store.save(Measurement("sensor-1", "temperature", 20, "C", "2026-12-05T22:00:00Z"))
    with pytest.raises(ValueError, match="future"):
        get_sensor_health(store, "sensor-1", "temperature", now=NOW)
