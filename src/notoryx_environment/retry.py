"""Deterministic exponential backoff for alert delivery retries."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential retry schedule with no random jitter."""

    initial_delay_seconds: float = 5.0
    multiplier: float = 2.0
    max_delay_seconds: float = 300.0

    def __post_init__(self) -> None:
        values = (
            ("initial_delay_seconds", self.initial_delay_seconds),
            ("multiplier", self.multiplier),
            ("max_delay_seconds", self.max_delay_seconds),
        )
        for name, value in values:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"{name} must be a finite number")
        if self.initial_delay_seconds <= 0:
            raise ValueError("initial_delay_seconds must be positive")
        if self.multiplier < 1:
            raise ValueError("multiplier must be at least 1")
        if self.max_delay_seconds < self.initial_delay_seconds:
            raise ValueError("max_delay_seconds cannot be less than initial_delay_seconds")

    def delay_seconds(self, attempt: int) -> float:
        """Return the delay for a one-based failed-attempt number."""
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise ValueError("attempt must be a positive integer")
        delay = float(self.initial_delay_seconds)
        for _ in range(attempt - 1):
            if delay >= self.max_delay_seconds / self.multiplier:
                return float(self.max_delay_seconds)
            delay *= self.multiplier
        return min(delay, float(self.max_delay_seconds))

    def next_attempt_at(
        self, attempt: int, *, now: datetime | None = None
    ) -> datetime:
        """Calculate the next retry instant from an aware clock value."""
        instant = now or datetime.now(timezone.utc)
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("now must include a timezone")
        return instant + timedelta(seconds=self.delay_seconds(attempt))
