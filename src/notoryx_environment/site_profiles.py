"""Versioned, deterministic JSON profiles for a site's sensor policies."""
from __future__ import annotations

import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .monitor import SensorPolicy

PROFILE_SCHEMA_VERSION = 1
_POLICY_FIELDS = {
    "max_age_seconds", "minimum", "maximum", "alert_threshold",
    "alert_severity", "alert_direction",
}


@dataclass(frozen=True)
class SiteProfile:
    """Immutable collection of per-sensor policies for one deployment site."""

    site_id: str
    policies: Mapping[str, SensorPolicy]

    def __post_init__(self) -> None:
        if not isinstance(self.site_id, str) or not self.site_id.strip():
            raise ValueError("site_id must be a non-empty string")
        if not isinstance(self.policies, Mapping):
            raise ValueError("policies must be a mapping of sensor IDs to SensorPolicy")
        normalized: dict[str, SensorPolicy] = {}
        for sensor_id, policy in self.policies.items():
            if not isinstance(sensor_id, str) or not sensor_id.strip():
                raise ValueError("policy sensor IDs must be non-empty strings")
            if not isinstance(policy, SensorPolicy):
                raise ValueError(f"policy for {sensor_id!r} must be a SensorPolicy")
            normalized[sensor_id] = policy
        object.__setattr__(self, "policies", MappingProxyType(dict(sorted(normalized.items()))))

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible representation with stable field names."""
        return {
            "schema_version": PROFILE_SCHEMA_VERSION,
            "site_id": self.site_id,
            "policies": {
                sensor_id: {
                    "max_age_seconds": policy.max_age_seconds,
                    "minimum": policy.minimum,
                    "maximum": policy.maximum,
                    "alert_threshold": policy.alert_threshold,
                    "alert_severity": policy.alert_severity,
                    "alert_direction": policy.alert_direction,
                }
                for sensor_id, policy in self.policies.items()
            },
        }

    def to_json(self) -> str:
        """Serialize deterministically for version control or offline transfer."""
        return json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )

    @classmethod
    def from_json(cls, document: str) -> "SiteProfile":
        """Parse and validate a profile; reject unknown schema and policy fields."""
        try:
            payload = json.loads(document)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("profile must be valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("profile root must be an object")
        if payload.get("schema_version") != PROFILE_SCHEMA_VERSION:
            raise ValueError(
                f"unsupported profile schema version: {payload.get('schema_version')!r}"
            )
        if set(payload) != {"schema_version", "site_id", "policies"}:
            raise ValueError("profile contains missing or unknown top-level fields")
        raw_policies = payload["policies"]
        if not isinstance(raw_policies, dict):
            raise ValueError("policies must be an object")
        policies: dict[str, SensorPolicy] = {}
        for sensor_id, settings in raw_policies.items():
            if not isinstance(settings, dict):
                raise ValueError(f"policy for {sensor_id!r} must be an object")
            unknown = set(settings) - _POLICY_FIELDS
            if unknown:
                raise ValueError(
                    f"policy for {sensor_id!r} contains unknown fields: {sorted(unknown)}"
                )
            try:
                policies[sensor_id] = SensorPolicy(**settings)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid policy for sensor {sensor_id!r}: {exc}") from exc
        return cls(site_id=payload["site_id"], policies=policies)
