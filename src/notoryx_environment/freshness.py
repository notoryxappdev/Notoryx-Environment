"""Timestamp-based freshness checks for environmental measurements."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite

from .models import Measurement, Quality


def mark_stale(
    measurement: Measurement,
    max_age_seconds: float,
    *,
    now: datetime | None = None,
) -> Measurement:
    """Mark an old reading stale without mutating the original measurement.

    The observation timestamp must be ISO 8601 with an explicit UTC offset.
    Naive timestamps and future observations are rejected to avoid silently
    making unsafe assumptions about local time or clock synchronization.
    """
    if not isfinite(max_age_seconds) or max_age_seconds < 0:
        raise ValueError("max_age_seconds must be a finite, non-negative number")

    observed_at = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at must include a timezone offset")

    reference_time = now or datetime.now(timezone.utc)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        raise ValueError("now must include a timezone offset")

    age_seconds = (reference_time - observed_at).total_seconds()
    if age_seconds < 0:
        raise ValueError("observed_at cannot be in the future relative to now")
    if age_seconds <= max_age_seconds or measurement.quality is not Quality.VALID:
        return measurement

    return Measurement(
        sensor_id=measurement.sensor_id,
        metric=measurement.metric,
        value=measurement.value,
        unit=measurement.unit,
        observed_at=measurement.observed_at,
        quality=Quality.STALE,
        calibration_id=measurement.calibration_id,
    )
