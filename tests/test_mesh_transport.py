from types import SimpleNamespace

import pytest

from notoryx_environment.mesh_payload import (
    FRAME_HEADER_BYTES, PayloadTooLargeError, encode_record, unpack_measurements,
)
from notoryx_environment.mesh_transport import (
    InMemoryMeshTransport, PublishReport, SendReceipt, TransportContractError,
    TransportError, publish_measurements, validate_mesh_transport,
)
from notoryx_environment.models import Measurement, Quality


def reading(index=0, **changes):
    values = dict(sensor_id=f"weather-{index:02d}", metric="temperature", value=20.0 + index,
                  unit="C", observed_at="2026-12-06T11:59:00Z", quality=Quality.VALID)
    values.update(changes)
    return Measurement(**values)


def two_per_frame():
    size = FRAME_HEADER_BYTES + 2 * len(encode_record(reading()))
    return InMemoryMeshTransport(max_payload_bytes=size)


def decoded(transport):
    return [m for frame in transport.sent for m in unpack_measurements(frame)]


def test_readings_arrive_in_order_within_the_transport_limit():
    transport = two_per_frame()
    readings = [reading(i) for i in range(5)]
    report = publish_measurements(transport, iter(readings))
    assert decoded(transport) == readings
    assert all(len(frame) <= transport.max_payload_bytes for frame in transport.sent)
    assert report.complete
    assert report.sent == tuple(readings)
    assert report.unsent == report.withheld == ()
    assert [r.message_id for r in report.receipts] == ["memory-1", "memory-2", "memory-3"]
    assert [r.payload_bytes for r in report.receipts] == [len(f) for f in transport.sent]


@pytest.mark.parametrize("quality", [q for q in Quality if q is not Quality.VALID])
def test_unpublishable_readings_are_withheld_and_never_sent(quality):
    transport = two_per_frame()
    good, bad = reading(0), reading(1, quality=quality)
    report = publish_measurements(transport, [bad, good])
    assert decoded(transport) == [good]
    assert report.withheld == (bad,)
    assert report.sent == (good,)


def test_non_finite_sensor_fault_does_not_block_valid_readings():
    transport = two_per_frame()
    fault = reading(1, value=float("nan"), quality=Quality.SENSOR_FAULT)
    report = publish_measurements(transport, [fault, reading(0)])
    assert report.sent == (reading(0),)
    assert report.withheld == (fault,)


@pytest.mark.parametrize("retryable", [True, False])
def test_failure_stops_sending_and_reports_the_remainder(retryable):
    transport = two_per_frame()
    failure = TransportError("radio busy", retryable=retryable)
    transport.queue_outcomes(None, failure)
    readings = [reading(i) for i in range(6)]
    report = publish_measurements(transport, readings)
    assert not report.complete
    assert report.error is failure
    assert report.error.retryable is retryable
    assert report.sent == tuple(readings[:2])
    assert report.unsent == tuple(readings[2:])
    assert len(report.receipts) == len(transport.sent) == 1


def test_unsent_readings_can_be_published_again():
    transport = two_per_frame()
    transport.queue_outcomes(None, TransportError("busy", retryable=True))
    readings = [reading(i) for i in range(6)]
    report = publish_measurements(transport, readings)
    assert publish_measurements(transport, report.unsent).complete
    assert decoded(transport) == readings


def test_oversized_reading_raises_before_anything_is_sent():
    transport = two_per_frame()
    with pytest.raises(PayloadTooLargeError):
        publish_measurements(transport, [reading(0), reading(1), reading(2, sensor_id="x" * 200)])
    assert transport.sent == []


def test_empty_input_is_complete_without_sending():
    transport = two_per_frame()
    assert publish_measurements(transport, []) == PublishReport((), (), (), ())
    assert transport.sent == []


def test_non_measurement_is_rejected_before_sending():
    transport = two_per_frame()
    with pytest.raises(TypeError, match="Measurement"):
        publish_measurements(transport, [reading(), "reading"])
    assert transport.sent == []


def test_unexpected_exceptions_propagate():
    def broken(payload):
        raise RuntimeError("adapter bug")
    transport = SimpleNamespace(name="broken", max_payload_bytes=100, send=broken)
    with pytest.raises(RuntimeError, match="adapter bug"):
        publish_measurements(transport, [reading()])


def test_send_must_return_a_receipt():
    transport = SimpleNamespace(name="bad", max_payload_bytes=100, send=lambda payload: True)
    with pytest.raises(TransportContractError, match="SendReceipt"):
        publish_measurements(transport, [reading()])


@pytest.mark.parametrize("changes, message", [
    (dict(name=""), "name"),
    (dict(name=None), "name"),
    (dict(max_payload_bytes=FRAME_HEADER_BYTES), "max_payload_bytes"),
    (dict(max_payload_bytes=True), "max_payload_bytes"),
    (dict(max_payload_bytes="100"), "max_payload_bytes"),
    (dict(send=None), "send"),
])
def test_invalid_transport_shapes_are_rejected(changes, message):
    values = dict(name="radio", max_payload_bytes=100, send=lambda payload: None)
    values.update(changes)
    with pytest.raises(TransportContractError, match=message):
        validate_mesh_transport(SimpleNamespace(**values))


def test_memory_transport_enforces_its_limit_as_a_permanent_failure():
    transport = InMemoryMeshTransport(max_payload_bytes=10)
    with pytest.raises(TransportError) as caught:
        transport.send(b"x" * 11)
    assert caught.value.retryable is False
    assert transport.sent == []


@pytest.mark.parametrize("payload", [b"", "text", None])
def test_memory_transport_requires_bytes(payload):
    with pytest.raises(TypeError):
        InMemoryMeshTransport(max_payload_bytes=10).send(payload)


def test_scripted_outcomes_must_be_transport_errors():
    with pytest.raises(TypeError):
        InMemoryMeshTransport(max_payload_bytes=10).queue_outcomes(RuntimeError("no"))


@pytest.mark.parametrize("arguments", [
    ("", 1), ("radio", 0), ("radio", True), ("radio", 1, ""), ("radio", 1, 7),
])
def test_invalid_receipts_are_rejected(arguments):
    with pytest.raises(ValueError):
        SendReceipt(*arguments)


def test_retryable_must_be_boolean():
    with pytest.raises(TypeError):
        TransportError("busy", retryable=1)
