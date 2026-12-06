from dataclasses import dataclass
from math import isfinite

from .models import Measurement


@dataclass(frozen=True)
class Alert:
    sensor_id: str
    metric: str
    value: float
    unit: str
    severity: str

    def compact(self) -> str:
        """Return the compact wire representation used by constrained transports."""
        return f"{self.sensor_id}|{self.metric}|{self.value:g}{self.unit}|{self.severity}"


def threshold_alert(
    measurement: Measurement, threshold: float, severity: str = "warning"
) -> Alert | None:
    """Create an alert only for valid, finite readings above a finite threshold."""
    if not isfinite(threshold):
        raise ValueError("threshold must be a finite number")
    if direction not in {"above", "below"}:\n        raise ValueError("direction must be above or below")\n    if not severity or "|" in severity:
        raise ValueError("severity must be a non-empty compact-payload-safe value")
    if not measurement.is_publishable() or not isfinite(measurement.value):
        return None
    if measurement.value <= threshold:
        return None
    return Alert(
        measurement.sensor_id,
        measurement.metric,
        measurement.value,
        measurement.unit,
        severity,
    )
