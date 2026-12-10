"""Previewable age-based retention for local environmental measurements."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .models import Quality
from .storage import MeasurementStore


@dataclass(frozen=True)
class RetentionReport:
    """Result of a retention preview or execution."""
    cutoff: datetime
    eligible_count: int
    deleted_count: int
    dry_run: bool


@dataclass(frozen=True)
class RetentionPolicy:
    """Delete measurements older than a fixed age, with preview by default."""
    max_age: timedelta

    def __post_init__(self) -> None:
        if not isinstance(self.max_age, timedelta) or self.max_age <= timedelta(0):
            raise ValueError("max_age must be a positive timedelta")

    def run(
        self, store: MeasurementStore, *, now: datetime | None = None,
        dry_run: bool = True, sensor_id: str | None = None,
        quality: Quality | None = None,
    ) -> RetentionReport:
        """Preview or execute scoped pruning; callers must explicitly disable dry_run."""
        if not isinstance(dry_run, bool):
            raise ValueError("dry_run must be a boolean")
        instant = now or datetime.now(timezone.utc)
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("now must include a timezone")
        cutoff = instant.astimezone(timezone.utc) - self.max_age
        eligible = store.count_before(cutoff, sensor_id=sensor_id, quality=quality)
        deleted = 0 if dry_run else store.prune_before(cutoff, sensor_id=sensor_id, quality=quality)
        return RetentionReport(cutoff, eligible, deleted, dry_run)
