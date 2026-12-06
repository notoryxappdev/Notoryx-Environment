import math

import pytest

from notoryx_environment.units import convert_value, supported_units


def test_temperature_conversion_handles_offsets():
    assert convert_value(32, "F", "C") == pytest.approx(0)
    assert convert_value(0, "C", "K") == pytest.approx(273.15)


def test_pressure_length_and_speed_conversion():
    assert convert_value(1, "bar", "kPa") == pytest.approx(100)
    assert convert_value(100, "cm", "m") == pytest.approx(1)
    assert convert_value(36, "km/h", "m/s") == pytest.approx(10)


def test_rejects_unknown_and_cross_dimension_units():
    with pytest.raises(ValueError, match="unsupported"):
        convert_value(1, "psi", "Pa")
    with pytest.raises(ValueError, match="same dimension"):
        convert_value(1, "C", "Pa")


def test_rejects_non_finite_input_and_output():
    with pytest.raises(ValueError, match="finite"):
        convert_value(math.inf, "C", "F")


def test_supported_units_are_grouped():
    assert "temperature" in supported_units()
    assert "hPa" in supported_units()["pressure"]
