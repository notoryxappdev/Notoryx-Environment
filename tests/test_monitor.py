from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Quality
from notoryx_environment.monitor import EnvironmentMonitor, SensorPolicy
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.storage import MeasurementStore


NOW = datetime(2026, 12, 5, 21, 0, tzinfo=timezone.utc)


def test_monitor_validates_persists_and_alerts(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    monitor = EnvironmentMonitor(store)
    sensor = SimulatedSensor("water-1", "water_level", "m", [4.5])

    result = monitor.process(
        sensor,
        "2026-12-05T20:59:30Z",
        SensorPolicy(max_age_seconds=120, minimum=0, maximum=10, alert_threshold=4),
        now=NOW,
    )

    assert result.measurement.quality is Quality.VALID
    assert result.storage_id > 0
    assert result.alert is not None
    assert result.alert.compact() == "water-1|water_level|4.5m|warning"
    assert store.latest("water-1", "water_level") == result.measurement


def test_monitor_does_not_alert_on_out_of_range_reading(tmp_path):
    monitor = EnvironmentMonitor(MeasurementStore(tmp_path / "environment.sqlite3"))
    sensor = SimulatedSensor("water-1", "water_level", "m", [12])

    result = monitor.process(
        sensor,
        "2026-12-05T20:59:30Z",
        SensorPolicy(max_age_seconds=120, maximum=10, alert_threshold=10),
        now=NOW,
    )

    assert result.measurement.quality is Quality.OUT_OF_RANGE
    assert result.alert is None


def test_monitor_records_stale_reading_but_does_not_alert(tmp_path):
    monitor = EnvironmentMonitor(MeasurementStore(tmp_path / "environment.sqlite3"))
    sensor = SimulatedSensor("weather-1", "temperature", "C", [25])

    result = monitor.process(
        sensor,
        "2026-12-05T20:00:00Z",
        SensorPolicy(max_age_seconds=60, alert_threshold=20),
        now=NOW,
    )

    assert result.measurement.quality is Quality.STALE
    assert result.alert is None
    assert result.storage_id > 0


def test_policy_rejects_invalid_range():
    with pytest.raises(ValueError, match="minimum"):
        SensorPolicy(minimum=10, maximum=1)


def test_policy_rejects_invalid_threshold():
    with pytest.raises(ValueError, match="alert_threshold"):
        SensorPolicy(alert_threshold=float("inf"))
