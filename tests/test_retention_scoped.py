from datetime import datetime, timedelta, timezone

from notoryx_environment.models import Measurement, Quality
from notoryx_environment.retention import RetentionPolicy
from notoryx_environment.storage import MeasurementStore

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_scoped_preview_and_execution_match_exact_sensor_and_quality(tmp_path):
    store = MeasurementStore(tmp_path / "retention.sqlite3")
    store.save(Measurement("s1", "temperature", 10, "C", "2026-12-05T10:00:00Z", Quality.VALID))
    store.save(Measurement("s1", "temperature", 11, "C", "2026-12-05T10:00:00Z", Quality.STALE))
    store.save(Measurement("s2", "temperature", 12, "C", "2026-12-05T10:00:00Z", Quality.VALID))
    policy = RetentionPolicy(timedelta(days=1))
    preview = policy.run(store, now=NOW, sensor_id="s1", quality=Quality.STALE)
    assert preview.eligible_count == 1 and preview.deleted_count == 0
    assert store.count_before(NOW - timedelta(days=1)) == 3
    result = policy.run(store, now=NOW, dry_run=False, sensor_id="s1", quality=Quality.STALE)
    assert result.deleted_count == 1
    assert store.count_before(NOW - timedelta(days=1)) == 2


def test_scoped_count_rejects_invalid_quality(tmp_path):
    store = MeasurementStore(tmp_path / "retention.sqlite3")
    import pytest
    with pytest.raises(ValueError, match="Quality"):
        store.count_before(NOW, quality="stale")
