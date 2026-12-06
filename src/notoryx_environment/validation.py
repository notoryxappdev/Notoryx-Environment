from .models import Measurement, Quality

def validate(measurement: Measurement, minimum: float | None = None, maximum: float | None = None) -> Measurement:
    if minimum is not None and measurement.value < minimum or maximum is not None and measurement.value > maximum:
        return Measurement(measurement.sensor_id, measurement.metric, measurement.value, measurement.unit, measurement.observed_at, Quality.OUT_OF_RANGE, measurement.calibration_id)
    return measurement
