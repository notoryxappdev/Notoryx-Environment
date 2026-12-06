"""Orchestrate sensor reads, validation, freshness, storage, and alerts."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Protocol

from .alerts import Alert, threshold_alert
from .freshness import mark_stale
from .models import Measurement
from .storage import MeasurementStore
from .validation import validate


class Sensor(Protocol):
    """Minimal interface implemented by simulators and hardware adapters."""

    def read(self, timestamp: str) -> Measurement:
        """Acquire one measurement using the supplied observation timestamp."""
        ...


@dataclass(frozen=True)
class SensorPolicy:
    """Per-sensor validation, freshness, and optional alert configuration."""

    max_age_seconds: float = 300
    minimum: float | None = None
    maximum: float | None = None
    alert_threshold: float | None = None
    alert_severity: str = "warning"
    alert_direction: str = "above"

    def __post_init__(self) -> None:
        if not isfinite(self.max_age_seconds) or self.max_age_seconds < 0:
            raise ValueError("max_age_seconds must be finite and non-negative")
        if self.minimum is not None and not isfinite(self.minimum):
            raise ValueError("minimum must be finite")
        if self.maximum is not None and not isfinite(self.maximum):
            raise ValueError("maximum must be finite")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("minimum cannot be greater than maximum")
        if self.alert_threshold is not None and not isfinite(self.alert_threshold):
            raise ValueError("alert_threshold must be finite")
        if self.alert_direction not in {"above", "below"}:
            raise ValueError("alert_direction must be above or below")
        if not self.alert_severity or "|" in self.alert_severity:
            raise ValueError("alert_severity must be non-empty and cannot contain '|' ")


@dataclass(frozen=True)
class MonitorResult:
    measurement: Measurement
    storage_id: int
    alert: Alert | None


class EnvironmentMonitor:
    """Run a complete local processing cycle for one sensor observation."""

    def __init__(self, store: MeasurementStore) -> None:
        self.store = store

    def process(
        self,
        sensor: Sensor,
        observed_at: str,
        policy: SensorPolicy | None = None,
        *,
        now: datetime | None = None,
    ) -> MonitorResult:
        """Read, quality-check, persist, and optionally alert on a sensor value."""
        active_policy = policy or SensorPolicy()
        measurement = sensor.read(observed_at)
        measurement = validate(
            measurement,
            minimum=active_policy.minimum,
            maximum=active_policy.maximum,
        )
        measurement = mark_stale(
            measurement,
            active_policy.max_age_seconds,
            now=now,
        )
        storage_id = self.store.save(measurement)
        alert = (
            threshold_alert(
                measurement,
                active_policy.alert_threshold,
                active_policy.alert_severity,
                direction=active_policy.alert_direction,
            )
            if active_policy.alert_threshold is not None
            else None
        )
        return MonitorResult(measurement, storage_id, alert)
