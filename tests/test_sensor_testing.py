from datetime import datetime, timezone

import pytest

from notoryx_environment.descriptors import SensorDescriptor
from notoryx_environment.models import Measurement, Quality
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.testing import SensorContractError, validate_sensor_adapter

STAMP = "2026-12-06T12:00:00Z"


def test_simulated_sensor_passes_adapter_contract():
    sensor = SimulatedSensor("weather-1", "temperature", "C", [18.5])
    descriptor = SensorDescriptor(
        "weather-1", "Weather sensor", ("temperature",), ("C",)
    )
    reading = validate_sensor_adapter(sensor, STAMP, descriptor=descriptor)
    assert reading.sensor_id == "weather-1"
    assert reading.value == 18.5


def test_rejects_adapter_without_read_method():
    with pytest.raises(SensorContractError, match="read"):
        validate_sensor_adapter(object(), STAMP)


class WrongIdentitySensor:
    sensor_id = "sensor-a"

    def read(self, timestamp):
        return Measurement("sensor-b", "temperature", 20, "C", timestamp, Quality.VALID)


class WrongTimestampSensor:
    sensor_id = "sensor-a"

    def read(self, timestamp):
        return Measurement(
            "sensor-a", "temperature", 20, "C",
            "2026-12-06T11:59:00Z", Quality.VALID,
        )


def test_rejects_identity_and_timestamp_mismatches():
    with pytest.raises(SensorContractError, match="sensor_id"):
        validate_sensor_adapter(WrongIdentitySensor(), STAMP)
    with pytest.raises(SensorContractError, match="observed_at"):
        validate_sensor_adapter(WrongTimestampSensor(), STAMP)


def test_rejects_naive_timestamp_before_reading():
    with pytest.raises(SensorContractError, match="timezone"):
        validate_sensor_adapter(
            SimulatedSensor("weather-1", "temperature", "C", [18]),
            "2026-12-06T12:00:00",
        )


def test_rejects_unsupported_descriptor_capability():
    sensor = SimulatedSensor("weather-1", "temperature", "C", [18])
    descriptor = SensorDescriptor(
        "weather-1", "Weather sensor", ("humidity",), ("% ",)
    )
    with pytest.raises(SensorContractError, match="does not declare support"):
        validate_sensor_adapter(sensor, STAMP, descriptor=descriptor)
