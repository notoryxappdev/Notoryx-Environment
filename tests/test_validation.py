import math

import pytest

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.validation import validate


def test_validation_marks_out_of_range_values():
    reading = Measurement("s1", "temperature", 50, "C", "t")
    assert validate(reading, maximum=40).quality is Quality.OUT_OF_RANGE


def test_validation_preserves_existing_fault_quality():
    reading = Measurement("s1", "temperature", 50, "C", "t", Quality.SENSOR_FAULT)
    assert validate(reading, maximum=40) is reading


def test_validation_marks_non_finite_sensor_values_as_faults():
    reading = Measurement("s1", "temperature", math.nan, "C", "t")
    assert validate(reading).quality is Quality.SENSOR_FAULT


def test_validation_rejects_inverted_range():
    reading = Measurement("s1", "temperature", 20, "C", "t")
    with pytest.raises(ValueError, match="minimum"):
        validate(reading, minimum=30, maximum=10)
