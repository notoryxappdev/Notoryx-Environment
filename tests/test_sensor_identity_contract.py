from datetime import datetime, timezone

import pytest

from notoryx_environment.models import Measurement
from notoryx_environment.testing import SensorContractError, validate_sensor_adapter

STAMP = "2026-12-06T12:00:00Z"


class AnonymousSensor:
    def read(self, timestamp):
        return Measurement("sensor-1", "temperature", 20, "C", timestamp)


class IdentifiedSensor:
    sensor_id = "sensor-1"

    def read(self, timestamp):
        return Measurement(self.sensor_id, "temperature", 20, "C", timestamp)


def test_stable_identity_can_be_required_for_commissioning():
    assert validate_sensor_adapter(IdentifiedSensor(), STAMP, require_sensor_id=True).sensor_id == "sensor-1"
    with pytest.raises(SensorContractError, match="stable sensor_id"):
        validate_sensor_adapter(AnonymousSensor(), STAMP, require_sensor_id=True)


def test_optional_identity_preserves_existing_adapter_compatibility():
    assert validate_sensor_adapter(AnonymousSensor(), STAMP).sensor_id == "sensor-1"


def test_identity_requirement_flag_must_be_boolean():
    with pytest.raises(SensorContractError, match="require_sensor_id"):
        validate_sensor_adapter(IdentifiedSensor(), STAMP, require_sensor_id=1)
