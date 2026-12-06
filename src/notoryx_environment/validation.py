from math import isfinite

from .models import Measurement, Quality


def validate(
    measurement: Measurement,
    minimum: float | None = None,
    maximum: float | None = None,
) -> Measurement:
    """Return a quality-marked copy when a reading violates its configured range."""
    if minimum is not None and not isfinite(minimum):
        raise ValueError("minimum must be a finite number")
    if maximum is not None and not isfinite(maximum):
        raise ValueError("maximum must be a finite number")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("minimum cannot be greater than maximum")
    if measurement.quality is not Quality.VALID:
        return measurement
    if not isfinite(measurement.value):
        quality = Quality.SENSOR_FAULT
    elif (
        (minimum is not None and measurement.value < minimum)
        or (maximum is not None and measurement.value > maximum)
    ):
        quality = Quality.OUT_OF_RANGE
    else:
        return measurement
    return Measurement(
        measurement.sensor_id,
        measurement.metric,
        measurement.value,
        measurement.unit,
        measurement.observed_at,
        quality,
        measurement.calibration_id,
    )
