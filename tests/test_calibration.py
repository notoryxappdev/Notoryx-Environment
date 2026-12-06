import math

import pytest

from notoryx_environment.calibration import Calibration, apply_calibration
from notoryx_environment.models import Measurement


def test_calibration_returns_new_measurement_with_profile_id():
    raw = Measurement("s1", "temperature", 20, "C", "2026-12-06T00:00:00Z")
    profile = Calibration("cal-2", "s1", "temperature", "C", scale=1.1, offset=-0.5)
    calibrated = apply_calibration(raw, profile)
    assert calibrated.value == pytest.approx(21.5)
    assert calibrated.calibration_id == "cal-2"
    assert raw.value == 20
    assert raw.calibration_id is None


def test_calibration_rejects_mismatched_sensor_metric_or_unit():
    profile = Calibration("cal-1", "s1", "temperature", "C")
    with pytest.raises(ValueError, match="sensor_id"):
        apply_calibration(Measurement("s2", "temperature", 1, "C", "t"), profile)
    with pytest.raises(ValueError, match="metric and unit"):
        apply_calibration(Measurement("s1", "humidity", 1, "%", "t"), profile)


def test_calibration_validates_profile_and_result():
    with pytest.raises(ValueError, match="scale"):
        Calibration("c", "s", "m", "u", scale=0)
    with pytest.raises(ValueError, match="finite"):
        Calibration("c", "s", "m", "u", offset=math.inf)
    profile = Calibration("c", "s", "m", "u", scale=1e308)
    with pytest.raises(ValueError, match="calibrated value"):
        apply_calibration(Measurement("s", "m", 1e308, "u", "t"), profile)
