from notoryx_environment.monitor import SensorPolicy
from notoryx_environment.registry import SensorRegistry
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.site_profiles import SiteProfile


def test_preview_profile_reports_changes_without_mutating_registry():
    registry = SensorRegistry()
    original = SensorPolicy(maximum=10)
    registry.register(SimulatedSensor("sensor-a", "temperature", "C", [20]), original)
    registry.register(SimulatedSensor("sensor-b", "humidity", "%", [50]), SensorPolicy())
    profile = SiteProfile(
        "ridge",
        {
            "sensor-a": SensorPolicy(maximum=5),
            "sensor-b": SensorPolicy(),
            "sensor-c": SensorPolicy(maximum=100),
        },
    )
    preview = registry.preview_profile(profile)
    assert preview.updated_sensor_ids == ("sensor-a",)
    assert preview.unchanged_sensor_ids == ("sensor-b",)
    assert preview.unknown_sensor_ids == ("sensor-c",)
    assert registry.policy_for("sensor-a") == original


def test_preview_rejects_non_profile_values():
    import pytest
    registry = SensorRegistry()
    with pytest.raises(TypeError, match="SiteProfile"):
        registry.preview_profile(object())
