from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_release_claim_makes_item_immediately_available_without_retry(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    claim = outbox.claim_due(now=NOW, lease_seconds=60)[0]
    assert outbox.release_claim(item_id, claim["claim_token"], now=NOW + timedelta(seconds=1))
    available = outbox.claim_due(now=NOW + timedelta(seconds=2))
    assert len(available) == 1
    assert available[0]["id"] == item_id
    assert available[0]["attempts"] == 0


def test_stale_or_expired_claim_cannot_release_reassigned_item(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    first = outbox.claim_due(now=NOW, lease_seconds=5)[0]
    second = outbox.claim_due(now=NOW + timedelta(seconds=6), lease_seconds=60)[0]
    assert not outbox.release_claim(item_id, first["claim_token"], now=NOW + timedelta(seconds=7))
    assert not outbox.release_claim(item_id, second["claim_token"], now=NOW + timedelta(seconds=70))
    assert outbox.claim_due(now=NOW + timedelta(seconds=71))[0]["id"] == item_id


def test_release_claim_rejects_empty_token(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    with pytest.raises(ValueError, match="claim_token"):
        outbox.release_claim(1, " ")
