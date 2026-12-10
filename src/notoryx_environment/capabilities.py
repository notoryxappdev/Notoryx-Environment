"""Validate measurements against hardware-independent sensor descriptors."""
from __future__ import annotations

from .descriptors import SensorDescriptor
from .models import Measurement


def validate_sensor_capability(
    measurement: Measurement,
    descriptor: SensorDescriptor,
) -> Measurement:
    """Return the measurement when its identity, metric, and unit are supported.

    This checks declared capabilities only; it does not claim that a physical
    device is connected, calibrated, or producing trustworthy observations.
    """
    if measurement.sensor_id != descriptor.sensor_id:
        raise ValueError(
            f"measurement sensor_id {measurement.sensor_id!r} does not match "
            f"descriptor {descriptor.sensor_id!r}"
        )
    if not descriptor.supports(measurement.metric, measurement.unit):
        raise ValueError(
            f"sensor {descriptor.sensor_id!r} does not declare support for "
            f"{measurement.metric!r} in {measurement.unit!r}"
        )
    return measurement
