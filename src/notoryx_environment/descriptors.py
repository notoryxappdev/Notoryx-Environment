"""Validated, hardware-independent sensor capability metadata."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SensorDescriptor:
    """Describe a sensor without coupling metadata to a hardware vendor."""

    sensor_id: str
    display_name: str
    metrics: tuple[str, ...]
    units: tuple[str, ...]
    hardware_family: str | None = None
    firmware_version: str | None = None
    location_label: str | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("sensor_id", "display_name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if not self.metrics or any(not item.strip() for item in self.metrics):
            raise ValueError("metrics must contain non-empty names")
        if not self.units or any(not item.strip() for item in self.units):
            raise ValueError("units must contain non-empty symbols")
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("metrics must not contain duplicates")
        if len(set(self.units)) != len(self.units):
            raise ValueError("units must not contain duplicates")
        if any(not tag.strip() for tag in self.tags):
            raise ValueError("tags must contain non-empty values")

    def supports(self, metric: str, unit: str | None = None) -> bool:
        """Return whether this descriptor declares the requested capability."""
        return metric in self.metrics and (unit is None or unit in self.units)
