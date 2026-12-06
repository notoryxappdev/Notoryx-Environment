from datetime import datetime, timezone
import pytest
from notoryx_environment.monitor import EnvironmentMonitor, SensorPolicy
from notoryx_environment.registry import SensorRegistry
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.storage import MeasurementStore

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

def test_register_get_and_sorted_ids():
    registry = SensorRegistry()
    second = SimulatedSensor("sensor-b", "humidity", "%", [50])
    first = SimulatedSensor("sensor-a", "temperature", "C", [20])
    registry.register(second)
    registry.register(first)
    assert registry.sensor_ids() == ("sensor-a", "sensor-b")
    assert registry.get("sensor-a") is first

def test_duplicate_and_invalid_ids_are_rejected():
    registry = SensorRegistry()
    registry.register(SimulatedSensor("sensor-a", "temperature", "C", [20]))
    with pytest.raises(ValueError, match="already registered"):
        registry.register(SimulatedSensor("sensor-a", "humidity", "%", [50]))
    with pytest.raises(ValueError, match="sensor_id"):
        registry.register(object())

def test_registered_policy_is_used_by_monitor(tmp_path):
    registry = SensorRegistry()
    policy = SensorPolicy(maximum=10, alert_threshold=7, alert_severity="critical")
    registry.register(SimulatedSensor("water-1", "water_level", "m", [8]), policy)
    monitor = EnvironmentMonitor(MeasurementStore(tmp_path / "environment.sqlite3"))
    result = registry.process(monitor, "water-1", "2026-12-06T11:59:30Z", now=NOW)
    assert result.measurement.sensor_id == "water-1"
    assert result.alert is not None and result.alert.severity == "critical"
    assert registry.policy_for("water-1") == policy

def test_unknown_sensor_and_unregister_behavior():
    registry = SensorRegistry()
    with pytest.raises(KeyError, match="unknown sensor"):
        registry.get("missing")
    assert registry.unregister("missing") is False
    registry.register(SimulatedSensor("sensor-a", "temperature", "C", [20]))
    assert registry.unregister("sensor-a") is True
    assert registry.sensor_ids() == ()
