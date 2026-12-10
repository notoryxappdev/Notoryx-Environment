from datetime import datetime, timezone

import pytest

from notoryx_environment.monitor import EnvironmentMonitor, SensorPolicy
from notoryx_environment.registry import SensorRegistry
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.site_profiles import SiteProfile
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


def test_apply_site_profile_updates_registered_policies():
    registry = SensorRegistry()
    registry.register(SimulatedSensor("water-1", "water_level", "m", [3]))
    registry.register(SimulatedSensor("weather-1", "temperature", "C", [20]))
    profile = SiteProfile(
        "north-ridge",
        {
            "water-1": SensorPolicy(maximum=4, alert_threshold=3),
            "weather-1": SensorPolicy(minimum=-30, maximum=50),
        },
    )
    assert registry.apply_profile(profile) == ("water-1", "weather-1")
    assert registry.policy_for("water-1").maximum == 4
    assert registry.policy_for("weather-1").minimum == -30


def test_strict_profile_application_is_atomic_for_unknown_sensors():
    registry = SensorRegistry()
    original = SensorPolicy(maximum=10)
    registry.register(SimulatedSensor("water-1", "water_level", "m", [3]), original)
    profile = SiteProfile(
        "north-ridge",
        {
            "water-1": SensorPolicy(maximum=4),
            "weather-1": SensorPolicy(maximum=50),
        },
    )
    with pytest.raises(KeyError, match="unregistered"):
        registry.apply_profile(profile)
    assert registry.policy_for("water-1") == original
    assert registry.apply_profile(profile, strict=False) == ("water-1",)
