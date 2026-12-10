from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_outbox_persists_and_deduplicates_across_instances(tmp_path):
    path = tmp_path / "outbox.sqlite3"
    first = AlertOutbox(path)
    item_id = first.enqueue("event-1", "sensor|temperature|32C|warning", now=NOW)
    second = AlertOutbox(path)
    assert second.enqueue("event-1", "duplicate", now=NOW) == item_id
    assert second.pending_count() == 1
    assert second.due(now=NOW)[0]["payload"] == "sensor|temperature|32C|warning"


def test_reschedule_hides_item_until_retry_time_then_acknowledges(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event-2", "payload", now=NOW)
    retry = NOW + timedelta(minutes=5)
    assert outbox.reschedule(item_id, retry_at=retry, error="transport unavailable")
    assert outbox.due(now=NOW) == []
    due = outbox.due(now=retry)
    assert due[0]["attempts"] == 1
    assert outbox.acknowledge(item_id, delivered_at=retry)
    assert outbox.due(now=retry) == []
    assert outbox.pending_count() == 0


def test_validates_timestamps_limits_and_payloads(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    with pytest.raises(ValueError, match="timezone"):
        outbox.enqueue("event", "payload", now=datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="non-empty"):
        outbox.enqueue(" ", "payload", now=NOW)
    with pytest.raises(ValueError, match="limit"):
        outbox.due(now=NOW, limit=0)


def test_claim_prevents_second_worker_and_token_owns_acknowledgement(tmp_path):
    path = tmp_path / "outbox.sqlite3"
    first, second = AlertOutbox(path), AlertOutbox(path)
    item_id = first.enqueue("event-3", "payload", now=NOW)
    claim = first.claim_due(now=NOW, lease_seconds=30)
    assert len(claim) == 1 and claim[0]["id"] == item_id
    assert second.claim_due(now=NOW, lease_seconds=30) == []
    assert second.due(now=NOW) == []
    assert not second.acknowledge(item_id, delivered_at=NOW, claim_token="wrong")
    assert first.acknowledge(item_id, delivered_at=NOW, claim_token=claim[0]["claim_token"])


def test_expired_claim_can_be_recovered_and_old_token_is_rejected(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event-4", "payload", now=NOW)
    first = outbox.claim_due(now=NOW, lease_seconds=10)[0]
    recovered = outbox.claim_due(now=NOW + timedelta(seconds=11), lease_seconds=10)[0]
    assert recovered["id"] == item_id
    assert recovered["claim_token"] != first["claim_token"]
    assert not outbox.acknowledge(item_id, delivered_at=NOW, claim_token=first["claim_token"])
    assert outbox.acknowledge(
        item_id, delivered_at=NOW + timedelta(seconds=11),
        claim_token=recovered["claim_token"],
    )


def test_claim_validates_lease_and_limit(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    with pytest.raises(ValueError, match="lease_seconds"):
        outbox.claim_due(now=NOW, lease_seconds=0)
    with pytest.raises(ValueError, match="limit"):
        outbox.claim_due(now=NOW, limit=0)
