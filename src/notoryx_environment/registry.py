"""Register sensor instances by stable ID and associate processing policies."""
from __future__ import annotations

from datetime import datetime
from dataclasses import dataclass
from typing import Protocol

from .monitor import EnvironmentMonitor, MonitorResult, SensorPolicy
from .site_profiles import SiteProfile


@dataclass(frozen=True)
class SiteProfilePreview:
    updated_sensor_ids: tuple[str, ...]
    unchanged_sensor_ids: tuple[str, ...]
    unknown_sensor_ids: tuple[str, ...]


class IdentifiedSensor(Protocol):
    sensor_id: str

    def read(self, timestamp: str):
        """Return one measurement for the requested observation timestamp."""
        ...


class SensorRegistry:
    """In-memory registry; hardware provisioning and durable config are separate layers."""

    def __init__(self) -> None:
        self._sensors: dict[str, tuple[IdentifiedSensor, SensorPolicy]] = {}

    def register(self, sensor: IdentifiedSensor, policy: SensorPolicy | None = None) -> None:
        sensor_id = getattr(sensor, "sensor_id", None)
        if not isinstance(sensor_id, str) or not sensor_id.strip():
            raise ValueError("sensor must expose a non-empty sensor_id")
        if sensor_id in self._sensors:
            raise ValueError(f"sensor {sensor_id!r} is already registered")
        self._sensors[sensor_id] = (sensor, policy or SensorPolicy())

    def preview_profile(self, profile: SiteProfile) -> SiteProfilePreview:
        """Describe profile changes without mutating registry policies."""
        if not isinstance(profile, SiteProfile):
            raise TypeError("profile must be a SiteProfile")
        updated: list[str] = []
        unchanged: list[str] = []
        unknown: list[str] = []
        for sensor_id, policy in profile.policies.items():
            registration = self._sensors.get(sensor_id)
            if registration is None:
                unknown.append(sensor_id)
            elif registration[1] == policy:
                unchanged.append(sensor_id)
            else:
                updated.append(sensor_id)
        return SiteProfilePreview(
            updated_sensor_ids=tuple(sorted(updated)),
            unchanged_sensor_ids=tuple(sorted(unchanged)),
            unknown_sensor_ids=tuple(sorted(unknown)),
        )

    def apply_profile(self, profile: SiteProfile, *, strict: bool = True) -> tuple[str, ...]:
        """Apply profile policies to registered sensors and return updated IDs.

        In strict mode, unknown profile sensor IDs cause an error before any
        registry entry changes. Non-strict mode skips sensors not registered
        in this process, which supports partial site deployments.
        """
        if not isinstance(profile, SiteProfile):
            raise TypeError("profile must be a SiteProfile")
        if not isinstance(strict, bool):
            raise ValueError("strict must be a boolean")
        unknown = sorted(set(profile.policies) - set(self._sensors))
        if strict and unknown:
            raise KeyError(f"profile references unregistered sensors: {', '.join(unknown)}")
        updated: list[str] = []
        for sensor_id, policy in profile.policies.items():
            registration = self._sensors.get(sensor_id)
            if registration is None:
                continue
            self._sensors[sensor_id] = (registration[0], policy)
            updated.append(sensor_id)
        return tuple(sorted(updated))

    def unregister(self, sensor_id: str) -> bool:
        return self._sensors.pop(sensor_id, None) is not None

    def get(self, sensor_id: str) -> IdentifiedSensor:
        try:
            return self._sensors[sensor_id][0]
        except KeyError:
            raise KeyError(f"unknown sensor: {sensor_id}") from None

    def policy_for(self, sensor_id: str) -> SensorPolicy:
        try:
            return self._sensors[sensor_id][1]
        except KeyError:
            raise KeyError(f"unknown sensor: {sensor_id}") from None

    def process(
        self, monitor: EnvironmentMonitor, sensor_id: str, observed_at: str,
        *, now: datetime | None = None,
    ) -> MonitorResult:
        """Process one reading with the policy registered for this sensor."""
        registration = self._sensors.get(sensor_id)
        if registration is None:
            raise KeyError(f"unknown sensor: {sensor_id}")
        sensor, policy = registration
        return monitor.process(sensor, observed_at, policy, now=now)

    def sensor_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._sensors))
