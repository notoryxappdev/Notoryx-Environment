from dataclasses import dataclass
from .models import Measurement, Quality

@dataclass
class SimulatedSensor:
    sensor_id: str
    metric: str
    unit: str
    values: list[float]
    index: int = 0

    def read(self, timestamp: str) -> Measurement:
        if not self.values:
            return Measurement(self.sensor_id, self.metric, 0, self.unit, timestamp, Quality.SENSOR_FAULT)
        value = self.values[self.index % len(self.values)]
        self.index += 1
        return Measurement(self.sensor_id, self.metric, value, self.unit, timestamp)
