import pytest

from notoryx_environment.capabilities import validate_sensor_capability
from notoryx_environment.descriptors import SensorDescriptor
from notoryx_environment.models import Measurement


def descriptor():
    return SensorDescriptor(
        sensor_id="weather-01",
        display_name="Outdoor weather",
        metrics=("temperature", "humidity"),
        units=("C", "%"),
        hardware_family="generic",
        firmware_version="1.0",
        location_label="north",
        tags=("outdoor",),
    )


def test_accepts_declared_sensor_metric_and_unit():
    measurement = Measurement("weather-01", "temperature", 22.5, "C", "2026-01-01T00:00:00Z")
    assert validate_sensor_capability(measurement, descriptor()) is measurement


def test_rejects_sensor_identity_mismatch():
    measurement = Measurement("other", "temperature", 22.5, "C", "2026-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="does not match"):
        validate_sensor_capability(measurement, descriptor())


@pytest.mark.parametrize("metric,unit", [("pressure", "hPa"), ("temperature", "F")])
def test_rejects_undeclared_capability(metric, unit):
    measurement = Measurement("weather-01", metric, 22.5, unit, "2026-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="does not declare support"):
        validate_sensor_capability(measurement, descriptor())
