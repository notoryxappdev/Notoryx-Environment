"""Fixed-duration time-bucket downsampling for environmental measurements."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import floor
from collections.abc import Iterable

from .aggregation import MeasurementSummary, summarize_measurements
from .models import Measurement


@dataclass(frozen=True)
class MeasurementBucket:
    """Summary of one sensor/metric/unit within a UTC-aligned time bucket."""
    bucket_start: datetime
    bucket_end: datetime
    summary: MeasurementSummary


def downsample_measurements(
    measurements: Iterable[Measurement], *, interval: timedelta
) -> tuple[MeasurementBucket, ...]:
    """Group readings into fixed UTC buckets and summarize compatible series.

    Bucket boundaries align to the Unix epoch. Non-valid readings are excluded
    by the shared summary function; empty-quality buckets are omitted.
    """
    if not isinstance(interval, timedelta) or interval <= timedelta(0):
        raise ValueError("interval must be a positive timedelta")
    seconds = interval.total_seconds()
    if not seconds or not float(seconds) < float("inf"):
        raise ValueError("interval must have a finite positive duration")
    groups: dict[tuple[datetime, str, str, str], list[Measurement]] = defaultdict(list)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    for measurement in measurements:
        try:
            observed = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("measurement observed_at must be valid ISO 8601") from exc
        if observed.tzinfo is None or observed.utcoffset() is None:
            raise ValueError("measurement observed_at must include a timezone")
        instant = observed.astimezone(timezone.utc)
        bucket_index = floor(instant.timestamp() / seconds)
        bucket_start = epoch + interval * bucket_index
        key = (bucket_start, measurement.sensor_id, measurement.metric, measurement.unit)
        groups[key].append(measurement)

    result: list[MeasurementBucket] = []
    for (start, _, _, _), items in sorted(groups.items(), key=lambda item: item[0]):
        summary = summarize_measurements(items)
        if summary is not None:
            result.append(MeasurementBucket(start, start + interval, summary))
    return tuple(result)
