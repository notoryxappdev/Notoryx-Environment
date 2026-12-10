from datetime import datetime, timezone

import pytest

from notoryx_environment.outbox import AlertOutbox

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_retry_ceiling_excludes_exhausted_items_from_due_and_claim(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    assert outbox.reschedule(item_id, retry_at=NOW, error="first")
    assert outbox.reschedule(item_id, retry_at=NOW, error="second")
    assert outbox.due(now=NOW, max_attempts=3)[0]["attempts"] == 2
    assert outbox.due(now=NOW, max_attempts=2) == []
    assert outbox.claim_due(now=NOW, max_attempts=2) == []


def test_exhausted_lists_undelivered_items_for_operator_review(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    item_id = outbox.enqueue("event", "payload", now=NOW)
    outbox.reschedule(item_id, retry_at=NOW, error="offline")
    item = outbox.exhausted(1)[0]
    assert item["id"] == item_id
    assert item["attempts"] == 1
    assert item["last_error"] == "offline"
    assert outbox.exhausted(2) == []


def test_retry_ceiling_validation(tmp_path):
    outbox = AlertOutbox(tmp_path / "outbox.sqlite3")
    for value in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="max_attempts"):
            outbox.due(now=NOW, max_attempts=value)
    with pytest.raises(ValueError, match="max_attempts"):
        outbox.exhausted(0)
