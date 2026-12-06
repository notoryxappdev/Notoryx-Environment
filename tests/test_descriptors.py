import pytest

from notoryx_environment.descriptors import SensorDescriptor


def test_descriptor_reports_declared_capabilities():
    descriptor = SensorDescriptor(
        "weather-1", "Weather station", ("temperature", "humidity"),
        ("C", "%"), hardware_family="RAK WisBlock", tags=("outdoor", "roof"),
    )
    assert descriptor.supports("temperature")
    assert descriptor.supports("humidity", "%")
    assert not descriptor.supports("pressure")
    assert not descriptor.supports("temperature", "F")


def test_descriptor_is_immutable_and_rejects_invalid_metadata():
    descriptor = SensorDescriptor("s1", "Sensor", ("temperature",), ("C",))
    with pytest.raises(AttributeError):
        descriptor.sensor_id = "s2"
    with pytest.raises(ValueError, match="duplicates"):
        SensorDescriptor("s1", "Sensor", ("temperature", "temperature"), ("C",))
    with pytest.raises(ValueError, match="non-empty"):
        SensorDescriptor("", "Sensor", ("temperature",), ("C",))
