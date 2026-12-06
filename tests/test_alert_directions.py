from datetime import datetime, timezone

import pytest

from notoryx_environment.alerts import threshold_alert
from notoryx_environment.models import Measurement
from notoryx_environment.monitor import EnvironmentMonitor, SensorPolicy
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.storage import MeasurementStore


def test_threshold_alert_supports_below_direction():
    reading = Measurement("water-1", "water_level", 0.4, "m", "2026-12-05T20:00:00Z")
    assert threshold_alert(reading, 0.5, direction="below") is not None
    assert threshold_alert(reading, 0.3, direction="below") is None


def test_threshold_alert_rejects_unknown_direction():
    reading = Measurement("water-1", "water_level", 0.4, "m", "2026-12-05T20:00:00Z")
    with pytest.raises(ValueError, match="direction"):
        threshold_alert(reading, 0.5, direction="sideways")


def test_monitor_applies_below_policy(tmp_path):
    monitor = EnvironmentMonitor(MeasurementStore(tmp_path / "alerts.sqlite3"))
    sensor = SimulatedSensor("battery-1", "voltage", "V", [10.8])
    result = monitor.process(
        sensor, "2026-12-05T20:59:30Z",
        SensorPolicy(max_age_seconds=120, alert_threshold=11.0, alert_direction="below"),
        now=datetime(2026, 12, 5, 21, 0, tzinfo=timezone.utc),
    )
    assert result.alert is not None
