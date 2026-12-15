from concurrent.futures import ThreadPoolExecutor

import pytest

from notoryx_environment.mesh_pacing import (
    PacedMeshTransport, PacingDeferredError, PacingPolicy, SendPacer,
)
from notoryx_environment.mesh_payload import (
    FRAME_HEADER_BYTES, encode_record, unpack_measurements,
)
from notoryx_environment.mesh_transport import (
    InMemoryMeshTransport, TransportContractError, TransportError,
    publish_measurements, validate_mesh_transport,
)
from notoryx_environment.models import Measurement


class Clock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


def reading(index=0):
    return Measurement(f"weather-{index:02d}", "temperature", 20.0 + index, "C",
                       "2026-12-06T11:59:00Z")


def paced(policy, clock, max_payload_bytes=100):
    radio = InMemoryMeshTransport(max_payload_bytes=max_payload_bytes)
    return radio, PacedMeshTransport(radio, SendPacer(policy, clock=clock))


def test_first_send_is_immediate_and_the_next_waits_for_the_interval():
    clock = Clock()
    pacer = SendPacer(PacingPolicy(10), clock=clock)
    assert pacer.reserve() == 0
    assert pacer.reserve() == 10
    clock.now += 9
    assert pacer.reserve() == 1
    clock.now += 1
    assert pacer.reserve() == 0


def test_refused_reservations_do_not_extend_the_wait():
    clock = Clock()
    pacer = SendPacer(PacingPolicy(10), clock=clock)
    pacer.reserve()
    clock.now += 5
    assert [pacer.reserve() for _ in range(3)] == [5, 5, 5]


def test_checking_the_delay_does_not_use_a_slot():
    pacer = SendPacer(PacingPolicy(10), clock=Clock())
    assert pacer.delay_seconds() == pacer.delay_seconds() == 0
    assert pacer.reserve() == 0
    assert pacer.delay_seconds() == 10


def test_window_caps_sends_after_the_interval_has_passed():
    clock = Clock(0.0)
    pacer = SendPacer(PacingPolicy(1, max_sends=3, window_seconds=60), clock=clock)
    for second in (0, 1, 2):
        clock.now = second
        assert pacer.reserve() == 0
    clock.now = 10
    assert pacer.reserve() == 50
    clock.now = 60
    assert pacer.reserve() == 0
    assert pacer.reserve() == 1


def test_no_window_ever_exceeds_the_cap():
    clock = Clock(0.0)
    pacer = SendPacer(PacingPolicy(1, max_sends=4, window_seconds=30), clock=clock)
    sends = []
    for second in range(300):
        clock.now = float(second)
        if pacer.reserve() == 0:
            sends.append(second)
    assert len(sends) == 40
    assert all(sum(start <= s < start + 30 for s in sends) <= 4 for start in range(300))


def test_backward_clock_does_not_open_slots():
    clock = Clock(100.0)
    pacer = SendPacer(PacingPolicy(10), clock=clock)
    assert pacer.reserve() == 0
    clock.now = 0.0
    assert pacer.reserve() == 10
    clock.now = 110.0
    assert pacer.reserve() == 0


def test_concurrent_reservations_grant_one_slot():
    pacer = SendPacer(PacingPolicy(10), clock=Clock())
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: pacer.reserve(), range(64)))
    assert results.count(0) == 1


def test_early_send_is_deferred_without_reaching_the_radio():
    clock = Clock()
    radio, transport = paced(PacingPolicy(10), clock)
    transport.send(b"one")
    with pytest.raises(PacingDeferredError) as caught:
        transport.send(b"two")
    assert caught.value.retryable is True
    assert caught.value.retry_after_seconds == 10
    assert radio.sent == [b"one"]


def test_failed_attempt_still_uses_its_slot():
    radio, transport = paced(PacingPolicy(10), Clock())
    radio.queue_outcomes(TransportError("busy", retryable=True))
    with pytest.raises(TransportError, match="busy"):
        transport.send(b"one")
    with pytest.raises(PacingDeferredError):
        transport.send(b"one")
    assert radio.sent == []


def test_transports_sharing_a_pacer_share_its_limit():
    pacer = SendPacer(PacingPolicy(10), clock=Clock())
    first = PacedMeshTransport(InMemoryMeshTransport(max_payload_bytes=50), pacer)
    second = PacedMeshTransport(InMemoryMeshTransport(max_payload_bytes=50), pacer)
    first.send(b"one")
    with pytest.raises(PacingDeferredError):
        second.send(b"two")


def test_publishing_resumes_without_loss_or_duplicates():
    clock = Clock()
    size = FRAME_HEADER_BYTES + 2 * len(encode_record(reading()))
    radio, transport = paced(PacingPolicy(10), clock, size)
    readings = [reading(i) for i in range(5)]
    remaining, rounds = readings, 0
    while remaining:
        report = publish_measurements(transport, remaining)
        remaining = report.unsent
        rounds += 1
        if report.error is not None:
            assert isinstance(report.error, PacingDeferredError)
            clock.now += report.error.retry_after_seconds
    assert rounds == 3
    assert [m for frame in radio.sent for m in unpack_measurements(frame)] == readings


def test_wrapper_satisfies_the_transport_contract():
    radio, transport = paced(PacingPolicy(10), Clock(), 77)
    validate_mesh_transport(transport)
    assert (transport.name, transport.max_payload_bytes) == (radio.name, 77)


@pytest.mark.parametrize("arguments", [
    (0,), (-1,), (True,), ("1",), (float("nan"),), (float("inf"),),
    (1, 3), (1, None, 60), (1, 0, 60), (1, True, 60), (1, 2.5, 60),
    (1, 3, 0), (1, 3, float("inf")),
])
def test_invalid_policies_are_rejected(arguments):
    with pytest.raises(ValueError):
        PacingPolicy(*arguments)


def test_invalid_collaborators_are_rejected():
    pacer = SendPacer(PacingPolicy(1))
    with pytest.raises(TypeError, match="PacingPolicy"):
        SendPacer(1)
    with pytest.raises(TransportContractError):
        PacedMeshTransport(object(), pacer)
    with pytest.raises(TypeError, match="SendPacer"):
        PacedMeshTransport(InMemoryMeshTransport(max_payload_bytes=50), None)


def test_non_finite_clock_is_rejected():
    with pytest.raises(ValueError, match="clock"):
        SendPacer(PacingPolicy(1), clock=Clock(float("nan"))).reserve()
