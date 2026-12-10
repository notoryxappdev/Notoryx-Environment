"""Fixed-width UTC bucketing for environmental measurement histories."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import floor, fsum, isfinite

from .models import Measurement, Quality


@dataclass(frozen=True)
class MeasurementBucket:
    """Summary of valid readings in one fixed-width time interval."""

    sensor_id: str
    metric: str
    unit: str
    start_at: datetime
    end_at: datetime
    count: int
    minimum: float
    maximum: float
    mean: float


def bucket_measurements(
    measurements: Iterable[Measurement],
    interval_seconds: int,
    *,
    origin: datetime | None = None,
) -> list[MeasurementBucket]:
    """Group readings into deterministic, fixed-width UTC buckets.

    Buckets are aligned to the Unix epoch unless an aware origin is supplied.
    Non-valid and non-finite readings are excluded. Sensor, metric, and unit
    combinations remain separate; timestamps must be aware ISO 8601 values.
    Empty buckets are not synthesized.
    """
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or interval_seconds <= 0:
        raise ValueError("interval_seconds must be a positive integer")
    anchor = origin or datetime(1970, 1, 1, tzinfo=timezone.utc)
    if anchor.tzinfo is None or anchor.utcoffset() is None:
        raise ValueError("origin must include a timezone")
    anchor = anchor.astimezone(timezone.utc)

    grouped: dict[tuple[str, str, str, datetime], list[float]] = defaultdict(list)
    for measurement in measurements:
        if measurement.quality is not Quality.VALID or not isfinite(measurement.value):
            continue
        try:
            observed = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("measurement observed_at must be valid ISO 8601") from exc
        if observed.tzinfo is None or observed.utcoffset() is None:
            raise ValueError("measurement observed_at must include a timezone")
        instant = observed.astimezone(timezone.utc)
        offset = floor((instant - anchor).total_seconds() / interval_seconds)
        start = anchor + timedelta(seconds=offset * interval_seconds)
        grouped[(measurement.sensor_id, measurement.metric, measurement.unit, start)].append(
            float(measurement.value)
        )

    buckets = []
    for (sensor_id, metric, unit, start), values in grouped.items():
        buckets.append(
            MeasurementBucket(
                sensor_id=sensor_id,
                metric=metric,
                unit=unit,
                start_at=start,
                end_at=start + timedelta(seconds=interval_seconds),
                count=len(values),
                minimum=min(values),
                maximum=max(values),
                mean=fsum(values) / len(values),
            )
        )
    return sorted(buckets, key=lambda item: (item.start_at, item.sensor_id, item.metric, item.unit))
