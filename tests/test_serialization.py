import pytest
from notoryx_environment.models import Measurement, Quality
from notoryx_environment.serialization import (SCHEMA_VERSION, dumps_measurement,
    loads_measurement, measurement_from_dict, measurement_to_dict)

def sample():
    return Measurement("weather-01", "temperature", 21.75, "C",
                       "2026-12-06T11:59:00Z", Quality.STALE, "cal-2026-01")

def test_json_round_trip_preserves_all_fields():
    assert loads_measurement(dumps_measurement(sample())) == sample()

def test_dictionary_is_versioned_and_complete():
    payload = measurement_to_dict(sample())
    assert payload["schema_version"] == SCHEMA_VERSION
    assert measurement_from_dict(payload) == sample()

@pytest.mark.parametrize("version", [0, 2, "1", True])
def test_unsupported_schema_version_is_rejected(version):
    payload = measurement_to_dict(sample())
    payload["schema_version"] = version
    with pytest.raises(ValueError, match="schema version"):
        measurement_from_dict(payload)

def test_unknown_and_missing_fields_are_rejected():
    payload = measurement_to_dict(sample())
    with pytest.raises(ValueError, match="unknown"):
        measurement_from_dict({**payload, "extra": "field"})
    del payload["unit"]
    with pytest.raises(ValueError, match="missing"):
        measurement_from_dict(payload)

@pytest.mark.parametrize("value", [True, float("inf"), float("nan"), "21.5"])
def test_invalid_numeric_values_are_rejected(value):
    payload = measurement_to_dict(sample())
    payload["value"] = value
    with pytest.raises(ValueError, match="value"):
        measurement_from_dict(payload)

def test_invalid_quality_and_calibration_id_are_rejected():
    payload = measurement_to_dict(sample())
    payload["quality"] = "unknown"
    with pytest.raises(ValueError, match="quality"):
        measurement_from_dict(payload)
    payload = measurement_to_dict(sample())
    payload["calibration_id"] = 123
    with pytest.raises(ValueError, match="calibration_id"):
        measurement_from_dict(payload)

def test_invalid_json_is_reported_as_value_error():
    with pytest.raises(ValueError, match="invalid measurement JSON"):
        loads_measurement("{not-json")
