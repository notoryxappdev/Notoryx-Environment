from dataclasses import dataclass
from enum import StrEnum

class Quality(StrEnum):
    VALID = "valid"
    STALE = "stale"
    OUT_OF_RANGE = "out-of-range"
    SENSOR_FAULT = "sensor-fault"

@dataclass(frozen=True)
class Measurement:
    sensor_id: str
    metric: str
    value: float
    unit: str
    observed_at: str
    quality: Quality = Quality.VALID
    calibration_id: str | None = None

    def is_publishable(self) -> bool:
        return self.quality is Quality.VALID
