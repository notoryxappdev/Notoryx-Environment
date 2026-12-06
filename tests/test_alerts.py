from notoryx_environment.alerts import threshold_alert
from notoryx_environment.models import Measurement

def test_alert_is_compact_and_optional():
    measurement = Measurement("s1", "water", 4.5, "m", "t")
    assert threshold_alert(measurement, 5) is None
    assert threshold_alert(measurement, 4).compact() == "s1|water|4.5m|warning"
