from datetime import datetime, timezone

import pytest

from notoryx_environment.calibration import Calibration, apply_calibration
from notoryx_environment.models import Measurement

START = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)
END = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_calibration_validity_window_is_half_open():
    calibration = Calibration("cal-1", "s1", "temperature", "C", 2, 1, START, END)
    assert calibration.is_valid_at(START)
    assert calibration.is_valid_at(datetime(2026, 12, 6, 11, tzinfo=timezone.utc))
    assert not calibration.is_valid_at(END)
    assert not calibration.is_valid_at(datetime(2026, 12, 6, 9, tzinfo=timezone.utc))


def test_apply_calibration_checks_measurement_timestamp():
    calibration = Calibration("cal-1", "s1", "temperature", "C", 2, 1, START, END)
    reading = Measurement("s1", "temperature", 10, "C", "2026-12-06T11:00:00Z")
    result = apply_calibration(reading, calibration)
    assert result.value == 21
    assert result.calibration_id == "cal-1"
    expired = Measurement("s1", "temperature", 10, "C", "2026-12-06T12:00:00Z")
    with pytest.raises(ValueError, match="outside calibration validity"):
        apply_calibration(expired, calibration)


def test_calibration_validity_bounds_must_be_aware_and_ordered():
    with pytest.raises(ValueError, match="valid_from"):
        Calibration("cal", "s1", "temperature", "C", valid_from=datetime(2026, 12, 6))
    with pytest.raises(ValueError, match="earlier"):
        Calibration("cal", "s1", "temperature", "C", valid_from=END, valid_until=START)
