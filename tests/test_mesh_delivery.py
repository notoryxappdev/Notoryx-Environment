from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.mesh_delivery import (
    DeliveryReport, FRAME_PREFIX, MeshDeliveryWorker, queue_measurements,
)
from notoryx_environment.mesh_pacing import PacedMeshTransport, PacingPolicy, SendPacer
from notoryx_environment.mesh_payload import unpack_measurements
from notoryx_environment.mesh_transport import (
    InMemoryMeshTransport, SendReceipt, TransportContractError, TransportError,
)
from notoryx_environment.models import Measurement, Quality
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


def reading(index=0, quality=Quality.VALID):
    return Measurement(f"weather-{index:02d}", "temperature", 20.0 + index, "C",
                       "2026-12-18T11:59:00Z", quality=quality)


def busy():
    return TransportError("queue full", retryable=True)


def setup(tmp_path, count=1, *outcomes, max_payload_bytes=60, **options):
    clock = Clock()
    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    radio = InMemoryMeshTransport(max_payload_bytes=max_payload_bytes)
    radio.queue_outcomes(*outcomes)
    ids = queue_measurements(outbox, [reading(i) for i in range(count)],
                             max_payload_bytes=max_payload_bytes, now=START)
    settings = dict(max_attempts=3, clock=clock) | options
    worker = MeshDeliveryWorker(outbox, radio, POLICY, **settings)
    return outbox, radio, clock, worker, ids


def test_queued_readings_are_sent_and_decode(tmp_path):
    outbox, radio, _, worker, ids = setup(tmp_path, 6)
    assert len(ids) > 1
    report = worker.run_once()
    assert report.delivered == tuple(ids)
    assert [m for f in radio.sent for m in unpack_measurements(f)] == [reading(i) for i in range(6)]
    assert outbox.pending_count() == 0
    assert worker.run_once().delivered == ()


def test_queuing_is_idempotent_and_skips_unpublishable_readings(tmp_path):
    outbox, *_ , ids = setup(tmp_path, 2)
    again = queue_measurements(outbox, [reading(0), reading(1), reading(5, quality=Quality.OUT_OF_RANGE)],
                               max_payload_bytes=60, now=START)
    assert again == ids
    assert outbox.pending_count() == len(ids)


def test_frames_survive_a_restart(tmp_path):
    outbox, _, clock, _, ids = setup(tmp_path, 1)
    radio = InMemoryMeshTransport(max_payload_bytes=60)
    fresh = MeshDeliveryWorker(AlertOutbox(tmp_path / "frames.sqlite3"), radio, POLICY,
                               max_attempts=3, clock=clock)
    assert fresh.run_once().delivered == tuple(ids)
    assert len(radio.sent) == 1


def test_retryable_failure_waits_with_growing_delay(tmp_path):
    outbox, radio, clock, worker, ids = setup(tmp_path, 1, busy(), busy())
    assert worker.run_once().rescheduled == tuple(ids)
    assert worker.run_once().rescheduled == ()  # Not due yet.
    clock.advance(10)
    assert worker.run_once().rescheduled == tuple(ids)
    clock.advance(19)
    assert worker.run_once() == DeliveryReport()
    clock.advance(1)
    assert worker.run_once().delivered == tuple(ids)


def test_attempt_limit_leaves_frame_for_an_operator(tmp_path):
    outbox, _, clock, worker, ids = setup(tmp_path, 1, busy(), busy(), busy(), max_attempts=2)
    worker.run_once()
    clock.advance(10)
    assert worker.run_once().exhausted == tuple(ids)
    clock.advance(3600)
    assert worker.run_once().delivered == ()
    assert [row["id"] for row in outbox.exhausted(2)] == ids
    assert outbox.exhausted(2)[0]["last_error"] == "queue full"


def test_permanent_failure_waits_the_longest_delay(tmp_path):
    outbox, _, clock, worker, ids = setup(
        tmp_path, 1, TransportError("no channel", retryable=False))
    assert worker.run_once().rescheduled == tuple(ids)
    clock.advance(299)
    assert worker.run_once().delivered == ()
    clock.advance(1)
    assert worker.run_once().delivered == tuple(ids)


def test_uncertain_send_is_recorded_and_not_repeated(tmp_path):
    outbox, radio, clock, worker, ids = setup(
        tmp_path, 1, TransportError("no reply", retryable=True, maybe_sent=True))
    assert worker.run_once().uncertain == tuple(ids)
    clock.advance(3600)
    assert worker.run_once().delivered == ()
    assert outbox.pending_count() == 0


def test_uncertain_send_is_repeated_when_allowed(tmp_path):
    _, radio, clock, worker, ids = setup(
        tmp_path, 1, TransportError("no reply", retryable=True, maybe_sent=True),
        resend_uncertain=True)
    assert worker.run_once().rescheduled == tuple(ids)
    clock.advance(10)
    assert worker.run_once().delivered == tuple(ids)


def test_pacing_stops_the_run_and_keeps_the_rest_due(tmp_path):
    clock = Clock()
    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    ids = queue_measurements(outbox, [reading(i) for i in range(6)], max_payload_bytes=60,
                             now=START)
    radio = InMemoryMeshTransport(max_payload_bytes=60)
    seconds = [0.0]
    paced = PacedMeshTransport(radio, SendPacer(PacingPolicy(30), clock=lambda: seconds[0]))
    worker = MeshDeliveryWorker(outbox, paced, POLICY, max_attempts=3, clock=clock)
    report = worker.run_once()
    assert report.delivered == tuple(ids[:1])
    assert report.deferred_seconds == 30
    assert outbox.health_snapshot(now=START)["leased"] == 0
    seconds[0] = 30
    assert worker.run_once().delivered == tuple(ids[1:2])


def test_unexpected_error_releases_claims_and_propagates(tmp_path):
    class Broken(InMemoryMeshTransport):
        def send(self, payload):
            raise KeyError("bug")

    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    queue_measurements(outbox, [reading(i) for i in range(6)], max_payload_bytes=60, now=START)
    worker = MeshDeliveryWorker(outbox, Broken(max_payload_bytes=60), POLICY,
                                max_attempts=3, clock=Clock())
    with pytest.raises(KeyError):
        worker.run_once()
    assert outbox.health_snapshot(now=START)["leased"] == 0
    assert outbox.stats(now=START)["due"] == outbox.pending_count()


def test_bad_receipt_is_a_contract_error_and_releases_claims(tmp_path):
    class Wrong(InMemoryMeshTransport):
        def send(self, payload):
            return "ok"

    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    queue_measurements(outbox, [reading()], max_payload_bytes=60, now=START)
    worker = MeshDeliveryWorker(outbox, Wrong(max_payload_bytes=60), POLICY,
                                max_attempts=3, clock=Clock())
    with pytest.raises(TransportContractError):
        worker.run_once()


def test_rows_that_are_not_frames_are_never_sent(tmp_path):
    outbox, radio, _, worker, ids = setup(tmp_path, 1)
    alert = outbox.enqueue("alert-1", "sensor|temperature|32C|warning", now=START)
    broken = outbox.enqueue("frame-bad", FRAME_PREFIX + "not base64!", now=START)
    report = worker.run_once()
    assert report.delivered == tuple(ids)
    assert report.foreign == (alert, broken)
    assert len(radio.sent) == 1
    assert outbox.due(now=START)[0]["attempts"] == 0


def test_claim_lost_to_another_worker_is_skipped(tmp_path):
    outbox, radio, clock, worker, ids = setup(tmp_path, 1, lease_seconds=5)

    class Late:
        name, max_payload_bytes = "late", 60

        def send(self, payload):
            clock.advance(10)
            return SendReceipt("late", len(payload))

    MeshDeliveryWorker(outbox, Late(), POLICY, max_attempts=3, clock=clock,
                       lease_seconds=5).run_once()
    assert outbox.pending_count() == 0
    assert radio.sent == []


def test_invalid_settings_are_rejected(tmp_path):
    outbox = AlertOutbox(tmp_path / "frames.sqlite3")
    radio = InMemoryMeshTransport(max_payload_bytes=60)
    with pytest.raises(TypeError, match="outbox"):
        MeshDeliveryWorker(None, radio, POLICY, max_attempts=1)
    with pytest.raises(TypeError, match="policy"):
        MeshDeliveryWorker(outbox, radio, None, max_attempts=1)
    for options in (dict(max_attempts=0), dict(max_attempts=1, lease_seconds=0)):
        with pytest.raises(ValueError):
            MeshDeliveryWorker(outbox, radio, POLICY, **options)
    worker = MeshDeliveryWorker(outbox, radio, POLICY, max_attempts=1,
                                clock=lambda: datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="timezone"):
        worker.run_once()
    with pytest.raises(TypeError):
        queue_measurements(outbox, ["reading"], max_payload_bytes=60)
