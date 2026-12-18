import pytest

from notoryx_environment.mesh_pacing import (
    PacedMeshTransport, PacingDeferredError, PacingPolicy, SendPacer,
)
from notoryx_environment.mesh_retry import RetryingMeshTransport
from notoryx_environment.mesh_transport import (
    InMemoryMeshTransport, TransportContractError, TransportError,
    publish_measurements, validate_mesh_transport,
)
from notoryx_environment.models import Measurement
from notoryx_environment.retry import RetryPolicy

POLICY = RetryPolicy(initial_delay_seconds=1, multiplier=2, max_delay_seconds=60)


class Clock:
    """A clock that only moves when something sleeps."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def busy():
    return TransportError("queue full", retryable=True)


def uncertain():
    return TransportError("no reply", retryable=True, maybe_sent=True)


def permanent():
    return TransportError("no channel", retryable=False)


def build(*outcomes, clock=None, **options):
    clock = clock or Clock()
    radio = InMemoryMeshTransport(max_payload_bytes=100)
    radio.queue_outcomes(*outcomes)
    settings = dict(max_attempts=3, max_wait_seconds=60, sleep=clock.sleep) | options
    return radio, clock, RetryingMeshTransport(radio, POLICY, **settings)


def test_success_does_not_wait():
    radio, clock, transport = build()
    validate_mesh_transport(transport)
    assert transport.send(b"frame").message_id == "memory-1"
    assert clock.sleeps == []


def test_retryable_failures_are_retried_with_growing_delays():
    radio, clock, transport = build(busy(), busy())
    transport.send(b"frame")
    assert clock.sleeps == [1, 2]
    assert radio.sent == [b"frame"]


def test_last_failure_is_raised_when_attempts_run_out():
    last = busy()
    radio, clock, transport = build(busy(), busy(), last)
    with pytest.raises(TransportError) as caught:
        transport.send(b"frame")
    assert caught.value is last
    assert caught.value.maybe_sent is False
    assert clock.sleeps == [1, 2]
    assert radio.sent == []


def test_permanent_failure_is_not_retried():
    radio, clock, transport = build(permanent())
    with pytest.raises(TransportError, match="no channel"):
        transport.send(b"frame")
    assert clock.sleeps == []


def test_frame_that_may_have_been_sent_is_not_repeated_by_default():
    radio, clock, transport = build(uncertain())
    with pytest.raises(TransportError) as caught:
        transport.send(b"frame")
    assert caught.value.maybe_sent is True
    assert (clock.sleeps, radio.sent) == ([], [])


def test_uncertain_frame_is_repeated_when_allowed():
    radio, clock, transport = build(uncertain(), resend_uncertain=True)
    transport.send(b"frame")
    assert (clock.sleeps, radio.sent) == ([1], [b"frame"])


@pytest.mark.parametrize("last", [busy, permanent])
def test_earlier_uncertainty_is_kept_on_the_final_error(last):
    _, _, transport = build(uncertain(), last(), resend_uncertain=True, max_attempts=2)
    with pytest.raises(TransportError) as caught:
        transport.send(b"frame")
    assert caught.value.maybe_sent is True


def test_wait_limit_stops_before_sleeping_past_it():
    _, clock, transport = build(busy(), busy(), busy(), max_attempts=9, max_wait_seconds=3.5)
    with pytest.raises(TransportError, match="queue full"):
        transport.send(b"frame")
    assert clock.sleeps == [1, 2]


def test_each_send_has_its_own_limits():
    radio, clock, transport = build(busy(), None, busy(), max_attempts=2, max_wait_seconds=1)
    transport.send(b"a")
    transport.send(b"b")
    assert clock.sleeps == [1, 1]
    assert radio.sent == [b"a", b"b"]


def paced(*outcomes, interval=10, **options):
    clock = Clock()
    radio = InMemoryMeshTransport(max_payload_bytes=100)
    radio.queue_outcomes(*outcomes)
    inner = PacedMeshTransport(radio, SendPacer(PacingPolicy(interval), clock=clock))
    settings = dict(max_attempts=1, max_wait_seconds=60, sleep=clock.sleep) | options
    return radio, clock, RetryingMeshTransport(inner, POLICY, **settings)


def test_pacing_waits_are_not_attempts():
    radio, clock, transport = paced()
    transport.send(b"a")
    transport.send(b"b")
    assert clock.sleeps == [10]
    assert radio.sent == [b"a", b"b"]


def test_retries_obey_pacing():
    radio, clock, transport = paced(busy(), max_attempts=2)
    transport.send(b"frame")
    # The backoff ends inside the pacing gap, so the rest of it is waited out.
    assert clock.sleeps == [1, 9]


def test_long_pacing_wait_is_reported_instead_of_slept():
    radio, clock, transport = paced(max_wait_seconds=5)
    transport.send(b"a")
    with pytest.raises(PacingDeferredError) as caught:
        transport.send(b"b")
    assert caught.value.retry_after_seconds == 10
    assert clock.sleeps == []


def test_unexpected_exceptions_are_not_retried():
    _, clock, transport = build()
    with pytest.raises(TypeError):
        transport.send("text")
    assert clock.sleeps == []


def test_publish_recovers_from_a_short_fault():
    radio, _, transport = build(None, busy())
    readings = [Measurement(f"weather-{i:02d}", "temperature", 20.0 + i, "C",
                            "2026-12-06T11:59:00Z") for i in range(6)]
    report = publish_measurements(transport, readings)
    assert report.complete
    assert report.sent == tuple(readings)
    assert len(radio.sent) == len(report.receipts) > 1


@pytest.mark.parametrize("changes", [
    dict(max_attempts=0), dict(max_attempts=True), dict(max_wait_seconds=-1),
    dict(max_wait_seconds=float("inf")), dict(max_wait_seconds=True),
])
def test_invalid_limits_are_rejected(changes):
    with pytest.raises(ValueError):
        build(**changes)


def test_invalid_collaborators_are_rejected():
    radio = InMemoryMeshTransport(max_payload_bytes=100)
    with pytest.raises(TransportContractError):
        RetryingMeshTransport(object(), POLICY, max_attempts=1, max_wait_seconds=0)
    with pytest.raises(TypeError, match="policy"):
        RetryingMeshTransport(radio, None, max_attempts=1, max_wait_seconds=0)
    with pytest.raises(TypeError, match="resend_uncertain"):
        build(resend_uncertain=1)
    with pytest.raises(TypeError, match="maybe_sent"):
        TransportError("x", retryable=True, maybe_sent=1)
