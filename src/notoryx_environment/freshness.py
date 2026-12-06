from datetime import datetime, timezone
from .models import Measurement, Quality

def mark_stale(measurement: Measurement, now: datetime, max_age_seconds: float) -> Measurement:
    observed = datetime.fromisoformat(measurement.observed_at.replace("Z", "+00:00"))
    current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    if (current - observed).total_seconds() > max_age_seconds:
        return Measurement(measurement.sensor_id, measurement.metric, measurement.value, measurement.unit, measurement.observed_at, Quality.STALE, measurement.calibration_id)
    return measurement
