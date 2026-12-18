import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.mesh_ack import (
    ACK_MAGIC, FRAME_ID_BYTES, apply_ack, decode_ack, encode_acks, frame_id, is_ack,
)
from notoryx_environment.mesh_delivery import MeshDeliveryWorker, queue_measurements
from notoryx_environment.mesh_payload import unpack_measurements
from notoryx_environment.mesh_transport import InMemoryMeshTransport, TransportError
from notoryx_environment.models import Measurement
from notoryx_environment.outbox import AlertOutbox
from notoryx_environment.retry import RetryPolicy

START = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
POLICY = RetryPolicy(initial_delay_seconds=10, multiplier=2, max_delay_seconds=300)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


def reading(index=0):
    return Measurement(f"weather-{index:02d}", "temperature", 20.0 + index, "C",
                       "2026-12-18T11:59:00Z")


def ids(count):
    return [bytes([i]) * FRAME_ID_BYTES for i in range(count)]


def test_frame_id_is_the_start_of_the_sha256_digest():
    assert frame_id(b"frame") == hashlib.sha256(b"frame").digest()[:8]
    with pytest.raises(TypeError):
        frame_id(b"")


def test_acks_round_trip_and_fit_the_budget():
    frames = encode_acks(ids(30), max_bytes=163)
    assert [len(f) for f in frames] == [3 + 20 * 8, 3 + 10 * 8]
    assert [i for f in frames for i in decode_ack(f)] == ids(30)
    assert all(is_ack(f) for f in frames)


def test_repeated_ids_are_sent_once_and_count_is_capped():
    assert decode_ack(encode_acks(ids(2) * 3, max_bytes=100)[0]) == tuple(ids(2))
    many = [i.to_bytes(8, "big") for i in range(300)]
    assert [f[2] for f in encode_acks(many, max_bytes=10_000)] == [255, 45]
    assert encode_acks([], max_bytes=100) == []


def test_acks_and_measurement_frames_cannot_be_confused():
    ack = encode_acks(ids(1), max_bytes=100)[0]
    with pytest.raises(ValueError):
        unpack_measurements(ack)
    frame = bytes([0x4E, 1, 0])
    assert not is_ack(frame) and not is_ack("text")
    with pytest.raises(ValueError, match="not an acknowledgement"):
        decode_ack(frame)


@pytest.mark.parametrize("payload, match", [
    (bytes([ACK_MAGIC, 2, 1]) + bytes(8), "version"),
    (bytes([ACK_MAGIC, 1, 0]), "length"),
    (bytes([ACK_MAGIC, 1, 2]) + bytes(8), "length"),
    (bytes([ACK_MAGIC, 1, 1]) + bytes(9), "length"),
    (bytes([ACK_MAGIC, 1]), "not an acknowledgement"),
])
def test_malformed_acks_are_rejected(payload, match):
    with pytest.raises(ValueError, match=match):
        decode_ack(payload)


def test_invalid_encode_input_is_rejected():
    with pytest.raises(ValueError, match="8 bytes"):
        encode_acks([b"short"], max_bytes=100)
    with pytest.raises(ValueError, match="at least"):
        encode_acks(ids(1), max_bytes=10)
    with pytest.raises(TypeError):
        encode_acks(ids(1), max_bytes=True)


def stack(tmp_path, *outcomes, count=1, max_attempts=3):
    clock = Clock()
    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    radio = InMemoryMeshTransport(max_payload_bytes=60)
    radio.queue_outcomes(*outcomes)
    queued = queue_measurements(outbox, [reading(i) for i in range(count)],
                                max_payload_bytes=60, now=START)
    worker = MeshDeliveryWorker(outbox, radio, POLICY, max_attempts=max_attempts,
                                ack_timeout_seconds=60, clock=clock)
    return outbox, radio, clock, worker, queued


def receiver_ack(radio, max_bytes=60):
    """What a receiving station would send back for every frame it heard."""
    return encode_acks([frame_id(f) for f in radio.sent], max_bytes=max_bytes)


def test_frame_waits_for_an_ack_then_is_delivered(tmp_path):
    outbox, radio, clock, worker, queued = stack(tmp_path, count=6)
    assert worker.run_once().awaiting == tuple(queued)
    assert outbox.pending_count() == len(queued)
    confirmed = [i for ack in receiver_ack(radio) for i in apply_ack(outbox, ack, now=clock())]
    assert confirmed == queued
    assert outbox.pending_count() == 0
    assert apply_ack(outbox, receiver_ack(radio)[0], now=clock()) == []
    clock.advance(3600)
    assert worker.run_once().awaiting == ()
    assert len(radio.sent) == len(queued)


def test_frame_is_sent_again_when_no_ack_arrives(tmp_path):
    outbox, radio, clock, worker, queued = stack(tmp_path)
    worker.run_once()
    clock.advance(59)
    assert worker.run_once().awaiting == ()
    clock.advance(1)
    assert worker.run_once().awaiting == tuple(queued)
    assert radio.sent[0] == radio.sent[1]
    apply_ack(outbox, receiver_ack(radio)[0], now=clock())
    assert outbox.pending_count() == 0


def test_unacknowledged_frame_is_left_after_the_attempt_limit(tmp_path):
    outbox, radio, clock, worker, queued = stack(tmp_path, max_attempts=2)
    worker.run_once()
    clock.advance(60)
    worker.run_once()
    clock.advance(60)
    assert worker.run_once().awaiting == ()
    assert len(radio.sent) == 2
    row = outbox.exhausted(2)[0]
    assert (row["id"], row["last_error"]) == (queued[0], "awaiting acknowledgement")
    apply_ack(outbox, receiver_ack(radio)[0], now=clock())  # A late ack still counts.
    assert outbox.exhausted(2) == []


def test_uncertain_send_waits_for_an_ack(tmp_path):
    outbox, radio, clock, worker, queued = stack(
        tmp_path, TransportError("no reply", retryable=True, maybe_sent=True))
    assert worker.run_once().awaiting == tuple(queued)
    clock.advance(60)
    assert worker.run_once().awaiting == tuple(queued)
    assert len(radio.sent) == 1


def test_failures_still_use_the_retry_policy(tmp_path):
    outbox, radio, clock, worker, queued = stack(
        tmp_path, TransportError("queue full", retryable=True))
    assert worker.run_once().rescheduled == tuple(queued)
    clock.advance(10)
    assert worker.run_once().awaiting == tuple(queued)


def test_ack_survives_a_restart_and_ignores_other_rows(tmp_path):
    outbox, radio, clock, worker, queued = stack(tmp_path)
    alert = outbox.enqueue("alert-1", "sensor|temperature|32C|warning", now=START)
    worker.run_once()
    reopened = AlertOutbox(tmp_path / "frames.sqlite3")
    assert apply_ack(reopened, receiver_ack(radio)[0], now=clock()) == queued
    assert apply_ack(reopened, encode_acks(ids(3), max_bytes=60)[0]) == []
    assert [row["id"] for row in reopened.due(now=clock())] == [alert]


def test_invalid_settings_are_rejected(tmp_path):
    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    radio = InMemoryMeshTransport(max_payload_bytes=60)
    for value in (0, -1, 1.5, True):
        with pytest.raises(ValueError, match="ack_timeout_seconds"):
            MeshDeliveryWorker(outbox, radio, POLICY, max_attempts=1, ack_timeout_seconds=value)
    with pytest.raises(TypeError):
        apply_ack(None, b"")
    with pytest.raises(ValueError):
        outbox.acknowledge_key_prefix(" ")
