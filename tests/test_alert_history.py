from datetime import datetime, timezone

import pytest

from notoryx_environment.alert_history import AlertHistory
from notoryx_environment.alerts import Alert


def test_alert_events_persist_and_return_newest_first(tmp_path):
    history = AlertHistory(tmp_path / "alerts.sqlite3")
    first = Alert("water-1", "level", 2.4, "m", "warning")
    second = Alert("water-1", "level", 3.1, "m", "critical")
    history.record(first, created_at=datetime(2026, 12, 6, 10, tzinfo=timezone.utc))
    history.record(second, created_at=datetime(2026, 12, 6, 11, tzinfo=timezone.utc))
    events = history.list_events()
    assert [event.alert for event in events] == [second, first]
    assert events[0].created_at == "2026-12-06T11:00:00Z"


def test_alert_history_validates_timestamp_and_limit(tmp_path):
    history = AlertHistory(tmp_path / "alerts.sqlite3")
    alert = Alert("s1", "temperature", 90, "C", "warning")
    with pytest.raises(ValueError, match="timezone"):
        history.record(alert, created_at=datetime(2026, 12, 6, 10))
    with pytest.raises(ValueError, match="limit"):
        history.list_events(limit=0)


def test_alert_history_survives_reopen(tmp_path):
    path = tmp_path / "alerts.sqlite3"
    alert = Alert("s1", "humidity", 95, "%", "warning")
    AlertHistory(path).record(alert)
    assert AlertHistory(path).list_events()[0].alert == alert
