from dataclasses import dataclass
from .models import Measurement

@dataclass(frozen=True)
class Alert:
    sensor_id: str
    metric: str
    value: float
    unit: str
    severity: str

    def compact(self) -> str:
        return f"{self.sensor_id}|{self.metric}|{self.value:g}{self.unit}|{self.severity}"

def threshold_alert(measurement: Measurement, threshold: float, severity: str = "warning") -> Alert | None:
    if measurement.value <= threshold:
        return None
    return Alert(measurement.sensor_id, measurement.metric, measurement.value, measurement.unit, severity)
