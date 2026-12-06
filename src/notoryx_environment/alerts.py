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
    measurement: Measurement,
    threshold: float,
    severity: str = "warning",
    *,
    direction: str = "above",
) -> Alert | None:
    """Create an alert when a valid finite reading crosses the selected threshold."""
    if not isfinite(threshold):
        raise ValueError("threshold must be a finite number")
    if direction not in {"above", "below"}:
        raise ValueError("direction must be above or below")
    if not severity or "|" in severity:
        raise ValueError("severity must be a non-empty compact-payload-safe value")
    if not measurement.is_publishable() or not isfinite(measurement.value):
        return None
    crossed = (
        measurement.value > threshold
        if direction == "above"
        else measurement.value < threshold
    )
    if not crossed:
        return None
    return Alert(
        measurement.sensor_id,
        measurement.metric,
        measurement.value,
        measurement.unit,
        severity,
    )
