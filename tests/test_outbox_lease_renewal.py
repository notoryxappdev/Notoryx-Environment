from datetime import datetime, timedelta, timezone

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_renew_lease_keeps_item_unavailable_past_original_expiry(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    claim = outbox.claim_due(now=NOW, lease_seconds=10)[0]
    renewed_at = NOW + timedelta(seconds=8)
    assert outbox.renew_lease(
        item_id, claim["claim_token"], now=renewed_at, lease_seconds=60
    )
    assert outbox.claim_due(now=NOW + timedelta(seconds=11)) == []
    assert outbox.renew_lease(
        item_id, claim["claim_token"], now=renewed_at, lease_seconds=60
    )


def test_expired_or_superseded_claim_cannot_be_renewed(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    old = outbox.claim_due(now=NOW, lease_seconds=5)[0]
    recovered = outbox.claim_due(now=NOW + timedelta(seconds=6), lease_seconds=30)[0]
    assert not outbox.renew_lease(
        item_id, old["claim_token"], now=NOW + timedelta(seconds=6)
    )
    assert outbox.renew_lease(
        item_id, recovered["claim_token"], now=NOW + timedelta(seconds=7)
    )


def test_renew_lease_validates_token_and_duration(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    claim = outbox.claim_due(now=NOW)[0]
    import pytest
    with pytest.raises(ValueError, match="claim_token"):
        outbox.renew_lease(item_id, " ")
    with pytest.raises(ValueError, match="lease_seconds"):
        outbox.renew_lease(item_id, claim["claim_token"], lease_seconds=0)
