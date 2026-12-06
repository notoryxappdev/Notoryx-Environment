"""Deterministic summaries for compatible environmental measurements."""
from __future__ import annotations

from dataclasses import dataclass
from math import fsum, isfinite
from statistics import median
from collections.abc import Iterable

from .models import Measurement, Quality


@dataclass(frozen=True)
class MeasurementSummary:
    sensor_id: str
    metric: str
    unit: str
    count: int
    minimum: float
    maximum: float
    mean: float
    median: float


def summarize_measurements(measurements: Iterable[Measurement]) -> MeasurementSummary | None:
    """Summarize valid finite readings for one sensor, metric, and unit.

    Non-valid quality states are excluded. Mixing sensors, metrics, or units
    raises rather than silently combining incompatible observations.
    """
    items = list(measurements)
    if not items:
        return None
    first = items[0]
    if any(
        item.sensor_id != first.sensor_id
        or item.metric != first.metric
        or item.unit != first.unit
        for item in items
    ):
        raise ValueError("measurements must share sensor_id, metric, and unit")
    values = [
        float(item.value) for item in items
        if item.quality is Quality.VALID and isfinite(item.value)
    ]
    if not values:
        return None
    return MeasurementSummary(
        sensor_id=first.sensor_id,
        metric=first.metric,
        unit=first.unit,
        count=len(values),
        minimum=min(values),
        maximum=max(values),
        mean=fsum(values) / len(values),
        median=float(median(values)),
    )
