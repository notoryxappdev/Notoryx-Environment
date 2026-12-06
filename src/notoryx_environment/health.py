"""Read-only sensor health snapshots derived from persisted measurements."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite

from .models import Measurement, Quality
from .storage import MeasurementStore


@dataclass(frozen=True)
class SensorHealth:
    sensor_id: str
    metric: str
    status: str
    last_measurement: Measurement | None
    age_seconds: float | None


def get_sensor_health(
    store: MeasurementStore,
    sensor_id: str,
    metric: str,
    *,
    now: datetime | None = None,
    max_age_seconds: float = 300,
) -> SensorHealth:
    """Classify the latest reading without modifying or creating measurements."""
    if not isfinite(max_age_seconds) or max_age_seconds < 0:
        raise ValueError("max_age_seconds must be finite and non-negative")
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None or reference.utcoffset() is None:
        raise ValueError("now must include a timezone")
    measurement = store.latest(sensor_id, metric)
    if measurement is None:
        return SensorHealth(sensor_id, metric, "missing", None, None)
    observed = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise ValueError("measurement timestamp must include a timezone")
    age = (reference - observed).total_seconds()
    if age < 0:
        raise ValueError("measurement timestamp cannot be in the future")
    if measurement.quality is Quality.STALE:
        status = "stale"
    elif measurement.quality is Quality.OUT_OF_RANGE:
        status = "out-of-range"
    elif measurement.quality is Quality.SENSOR_FAULT:
        status = "sensor-fault"
    elif age > max_age_seconds:
        status = "stale"
    else:
        status = "healthy"
    return SensorHealth(sensor_id, metric, status, measurement, age)
