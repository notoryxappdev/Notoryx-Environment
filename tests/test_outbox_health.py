from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_health_snapshot_reports_queue_states_and_next_retry(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    outbox.enqueue("leased", "leased", now=NOW)
    outbox.enqueue("ready", "ready", now=NOW)
    retry_id = outbox.enqueue("retry", "retry", now=NOW)
    outbox.reschedule(retry_id, retry_at=NOW + timedelta(minutes=5), error="radio offline")
    outbox.claim_due(now=NOW, lease_seconds=60, limit=1)
    snapshot = outbox.health_snapshot(now=NOW, max_attempts=3)
    assert snapshot["total"] == 3
    assert snapshot["pending"] == 3
    assert snapshot["due"] == 1
    assert snapshot["leased"] == 1
    assert snapshot["failed"] == 1
    assert snapshot["retry_waiting"] == 1
    assert snapshot["exhausted"] == 0
    assert snapshot["next_retry_at"] == (NOW + timedelta(minutes=5)).isoformat()


def test_health_snapshot_counts_exhausted_only_with_policy_ceiling(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("retry", "retry", now=NOW)
    outbox.reschedule(item_id, retry_at=NOW, error="failed once")
    outbox.reschedule(item_id, retry_at=NOW, error="failed twice")
    assert outbox.health_snapshot(now=NOW)["exhausted"] == 0
    assert outbox.health_snapshot(now=NOW, max_attempts=2)["exhausted"] == 1


def test_health_snapshot_validates_retry_ceiling(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    with pytest.raises(ValueError, match="max_attempts"):
        outbox.health_snapshot(now=NOW, max_attempts=0)
