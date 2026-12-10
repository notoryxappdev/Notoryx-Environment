"""Immutable, explicit calibration profiles for sensor measurements."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from math import isfinite

from .models import Measurement


@dataclass(frozen=True)
class Calibration:
    """Linear calibration with an optional half-open UTC validity window."""

    calibration_id: str
    sensor_id: str
    metric: str
    unit: str
    scale: float = 1.0
    offset: float = 0.0
    valid_from: datetime | None = None
    valid_until: datetime | None = None

    def __post_init__(self) -> None:
        for field_name in ("calibration_id", "sensor_id", "metric", "unit"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must not be empty")
        if isinstance(self.scale, bool) or not isinstance(self.scale, (int, float)) or not isfinite(self.scale) or self.scale == 0:
            raise ValueError("scale must be finite and non-zero")
        if isinstance(self.offset, bool) or not isinstance(self.offset, (int, float)) or not isfinite(self.offset):
            raise ValueError("offset must be finite")
        for name, value in (("valid_from", self.valid_from), ("valid_until", self.valid_until)):
            if value is not None and (not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{name} must include a timezone")
        if self.valid_from is not None and self.valid_until is not None:
            if self.valid_from >= self.valid_until:
                raise ValueError("valid_from must be earlier than valid_until")

    def is_valid_at(self, instant: datetime) -> bool:
        """Return whether an aware instant falls inside the configured window."""
        if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("instant must include a timezone")
        if self.valid_from is not None and instant < self.valid_from:
            return False
        if self.valid_until is not None and instant >= self.valid_until:
            return False
        return True


def apply_calibration(measurement: Measurement, calibration: Calibration) -> Measurement:
    """Return a calibrated copy only when the reading falls within calibration validity."""
    if measurement.sensor_id != calibration.sensor_id:
        raise ValueError("calibration sensor_id does not match measurement")
    if measurement.metric != calibration.metric or measurement.unit != calibration.unit:
        raise ValueError("calibration metric and unit must match measurement")
    if calibration.valid_from is not None or calibration.valid_until is not None:
        try:
            observed = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("measurement observed_at must be valid ISO 8601") from exc
        if observed.tzinfo is None or observed.utcoffset() is None:
            raise ValueError("measurement observed_at must include a timezone")
        if not calibration.is_valid_at(observed):
            raise ValueError("measurement timestamp falls outside calibration validity")
    value = measurement.value * calibration.scale + calibration.offset
    if not isfinite(value):
        raise ValueError("calibrated value must be finite")
    return replace(measurement, value=value, calibration_id=calibration.calibration_id)
