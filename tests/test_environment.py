from notoryx_environment.models import Quality
from notoryx_environment.simulator import SimulatedSensor
from notoryx_environment.validation import validate

def test_simulator_is_deterministic():
    sensor = SimulatedSensor("s1", "temperature", "C", [20, 21])
    assert [sensor.read("t").value for _ in range(3)] == [20, 21, 20]

def test_out_of_range_reading_is_not_publishable():
    reading = validate(SimulatedSensor("s1","temperature","C",[50]).read("t"), maximum=40)
    assert reading.quality is Quality.OUT_OF_RANGE
    assert not reading.is_publishable()
