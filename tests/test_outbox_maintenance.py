from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_stats_report_pending_due_leased_and_delivered(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    due_id = outbox.enqueue("due", "due payload", now=NOW - timedelta(minutes=5))
    leased_id = outbox.enqueue("leased", "leased payload", now=NOW - timedelta(minutes=4))
    delivered_id = outbox.enqueue("delivered", "delivered payload", now=NOW - timedelta(minutes=3))
    claim = outbox.claim_due(now=NOW, lease_seconds=60)
    assert {item["id"] for item in claim} == {due_id, leased_id, delivered_id}
    assert outbox.acknowledge(delivered_id, delivered_at=NOW, claim_token=next(
        item["claim_token"] for item in claim if item["id"] == delivered_id
    ))
    stats = outbox.stats(now=NOW)
    assert stats["total"] == 3
    assert stats["pending"] == 2
    assert stats["delivered"] == 1
    assert stats["due"] == 0
    assert stats["leased"] == 2
    assert stats["oldest_pending_at"] is not None


def test_purge_removes_only_old_delivered_rows(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    old_id = outbox.enqueue("old", "payload", now=NOW - timedelta(days=3))
    keep_id = outbox.enqueue("keep", "payload", now=NOW - timedelta(days=1))
    pending_id = outbox.enqueue("pending", "payload", now=NOW - timedelta(days=5))
    assert outbox.acknowledge(old_id, delivered_at=NOW - timedelta(days=2))
    assert outbox.acknowledge(keep_id, delivered_at=NOW - timedelta(hours=1))
    assert outbox.purge_delivered(before=NOW - timedelta(days=1)) == 1
    assert outbox.pending_count() == 1
    assert {item["id"] for item in outbox.due(now=NOW)} == {pending_id}
    assert outbox.stats(now=NOW)["delivered"] == 1


def test_purge_validates_cutoff_and_limit(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    with pytest.raises(ValueError, match="timezone"):
        outbox.purge_delivered(before=datetime(2026, 12, 6))
    with pytest.raises(ValueError, match="limit"):
        outbox.purge_delivered(before=NOW, limit=0)
