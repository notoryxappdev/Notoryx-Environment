"""Developer-facing checks for hardware-independent sensor adapters."""
from __future__ import annotations

from datetime import datetime

from .capabilities import validate_sensor_capability
from .descriptors import SensorDescriptor
from .models import Measurement


class SensorContractError(ValueError):
    """Raised when an adapter violates the core Sensor read contract."""


def validate_sensor_adapter(
    sensor: object,
    timestamp: str,
    *,
    descriptor: SensorDescriptor | None = None,
    require_sensor_id: bool = False,
) -> Measurement:
    """Read once and validate output, optionally requiring stable adapter identity.

    This is an opt-in development/commissioning check, not a continuous health
    monitor. Hardware exceptions are allowed to propagate to the caller.
    """
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise SensorContractError("timestamp must be a non-empty ISO 8601 string")
    try:
        instant = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SensorContractError("timestamp must be valid ISO 8601") from exc
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise SensorContractError("timestamp must include a timezone")
    if not isinstance(require_sensor_id, bool):
        raise SensorContractError("require_sensor_id must be a boolean")
    read = getattr(sensor, "read", None)
    if not callable(read):
        raise SensorContractError("sensor must provide a callable read(timestamp) method")
    sensor_id = getattr(sensor, "sensor_id", None)
    if require_sensor_id and (
        not isinstance(sensor_id, str) or not sensor_id.strip()
    ):
        raise SensorContractError("sensor must expose a non-empty stable sensor_id")
    measurement = read(timestamp)
    if not isinstance(measurement, Measurement):
        raise SensorContractError("sensor.read must return a Measurement")
    if sensor_id is not None and measurement.sensor_id != sensor_id:
        raise SensorContractError(
            f"measurement sensor_id {measurement.sensor_id!r} does not match adapter "
            f"{sensor_id!r}"
        )
    if measurement.observed_at != timestamp:
        raise SensorContractError(
            "measurement observed_at must match the timestamp supplied to read()"
        )
    if descriptor is not None:
        try:
            validate_sensor_capability(measurement, descriptor)
        except ValueError as exc:
            raise SensorContractError(str(exc)) from exc
    return measurement
