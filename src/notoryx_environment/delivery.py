"""Deterministic routing decisions for alert delivery adapters."""
from __future__ import annotations

from dataclasses import dataclass

from .alerts import Alert


_SEVERITY_RANK = {"info": 0, "notice": 1, "warning": 2, "critical": 3}


@dataclass(frozen=True)
class AlertDeliveryPolicy:
    """Select delivery channels and a minimum severity without doing I/O."""

    channels: tuple[str, ...] = ("local",)
    minimum_severity: str = "warning"
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.channels or any(not channel.strip() for channel in self.channels):
            raise ValueError("channels must contain non-empty names")
        if len(set(self.channels)) != len(self.channels):
            raise ValueError("channels must not contain duplicates")
        if self.minimum_severity not in _SEVERITY_RANK:
            raise ValueError("minimum_severity must be info, notice, warning, or critical")


def delivery_channels(alert: Alert, policy: AlertDeliveryPolicy) -> tuple[str, ...]:
    """Return configured channels when the alert meets the severity policy.

    This function only decides routing. It does not transmit, acknowledge,
    retry, or claim that an alert was delivered.
    """
    if not policy.enabled:
        return ()
    rank = _SEVERITY_RANK.get(alert.severity)
    if rank is None or rank < _SEVERITY_RANK[policy.minimum_severity]:
        return ()
    return policy.channels
