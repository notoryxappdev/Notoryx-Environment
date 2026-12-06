"""Immutable, explicit calibration profiles for sensor measurements."""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite

from .models import Measurement


@dataclass(frozen=True)
class Calibration:
    """Linear calibration: calibrated = raw * scale + offset."""

    calibration_id: str
    sensor_id: str
    metric: str
    unit: str
    scale: float = 1.0
    offset: float = 0.0

    def __post_init__(self) -> None:
        for field_name in ("calibration_id", "sensor_id", "metric", "unit"):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} must not be empty")
        if not isfinite(self.scale) or self.scale == 0:
            raise ValueError("scale must be finite and non-zero")
        if not isfinite(self.offset):
            raise ValueError("offset must be finite")


def apply_calibration(measurement: Measurement, calibration: Calibration) -> Measurement:
    """Return a calibrated copy; never mutate the supplied measurement."""
    if measurement.sensor_id != calibration.sensor_id:
        raise ValueError("calibration sensor_id does not match measurement")
    if measurement.metric != calibration.metric or measurement.unit != calibration.unit:
        raise ValueError("calibration metric and unit must match measurement")
    value = measurement.value * calibration.scale + calibration.offset
    if not isfinite(value):
        raise ValueError("calibrated value must be finite")
    return replace(measurement, value=value, calibration_id=calibration.calibration_id)
