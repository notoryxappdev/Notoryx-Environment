from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.retention import RetentionPolicy
from notoryx_environment.storage import MeasurementStore

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def _reading(timestamp):
    return Measurement("sensor-1", "temperature", 20.0, "C", timestamp, Quality.VALID)


def test_retention_defaults_to_non_destructive_preview(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(_reading("2026-12-05T11:59:59Z"))
    store.save(_reading("2026-12-05T12:00:00Z"))
    report = RetentionPolicy(timedelta(days=1)).run(store, now=NOW)
    assert report.dry_run is True
    assert report.eligible_count == 1
    assert report.deleted_count == 0
    assert len(store.list_measurements(limit=10)) == 2


def test_retention_execution_deletes_only_expired_measurements(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    store.save(_reading("2026-12-05T11:59:59Z"))
    store.save(_reading("2026-12-05T12:00:00Z"))
    report = RetentionPolicy(timedelta(days=1)).run(store, now=NOW, dry_run=False)
    assert report.eligible_count == 1
    assert report.deleted_count == 1
    assert len(store.list_measurements(limit=10)) == 1


def test_retention_validates_age_and_clock(tmp_path):
    store = MeasurementStore(tmp_path / "environment.sqlite3")
    with pytest.raises(ValueError, match="positive"):
        RetentionPolicy(timedelta(0))
    with pytest.raises(ValueError, match="timezone"):
        RetentionPolicy(timedelta(days=1)).run(
            store, now=datetime(2026, 12, 6, 12)
        )
