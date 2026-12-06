from datetime import datetime, timezone
from notoryx_environment.freshness import mark_stale
from notoryx_environment.models import Measurement, Quality

def test_old_measurement_becomes_stale():
    reading = Measurement("s", "temperature", 20, "C", "2026-01-01T00:00:00+00:00")
    result = mark_stale(reading, datetime(2026,1,1,0,10,tzinfo=timezone.utc), 60)
    assert result.quality is Quality.STALE
    assert not result.is_publishable()
