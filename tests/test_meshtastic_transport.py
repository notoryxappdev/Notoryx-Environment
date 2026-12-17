import threading
from types import SimpleNamespace

import pytest

from notoryx_environment.mesh_payload import unpack_measurements
from notoryx_environment.mesh_transport import (
    TransportContractError, TransportError, publish_measurements, validate_mesh_transport,
)
from notoryx_environment.meshtastic_transport import (
    MESHTASTIC_MAX_PAYLOAD_BYTES, MESHTASTIC_PRIVATE_APP_PORT, MeshtasticTransport,
)
from notoryx_environment.models import Measurement


class FakeInterface:
    """Stands in for a connected meshtastic interface."""

    class MeshInterfaceError(Exception):
        pass

    class BLEError(Exception):
        pass

    def __init__(self, error=None, *, connected=True, free=None, waiting=()):
        self.noProto = False
        self.failure = None
        self.isConnected = threading.Event()
        if connected:
            self.isConnected.set()
        self.queueStatus = None if free is None else SimpleNamespace(free=free)
        self.queue = dict(enumerate(waiting))
        self.error = error
        self.calls = []

    def sendData(self, data, **options):
        self.calls.append((data, options))
        if self.error:
            raise self.error
        return SimpleNamespace(id=0xAB)


def reading(index=0):
    return Measurement(f"weather-{index:02d}", "temperature", 20.0 + index, "C",
                       "2026-12-06T11:59:00Z")


def test_send_broadcasts_on_the_chosen_channel_and_private_port():
    interface = FakeInterface()
    receipt = MeshtasticTransport(interface, channel=3).send(b"frame")
    assert interface.calls == [(b"frame", dict(
        destinationId="^all", portNum=MESHTASTIC_PRIVATE_APP_PORT, wantAck=False,
        channelIndex=3, priority=None,
    ))]
    assert (receipt.transport, receipt.payload_bytes) == ("meshtastic", 5)
    assert receipt.message_id == "000000ab"


def test_published_readings_fit_and_decode():
    interface = FakeInterface()
    transport = MeshtasticTransport(interface, channel=1, port=300)
    validate_mesh_transport(transport)
    readings = [reading(i) for i in range(12)]
    assert publish_measurements(transport, readings).complete
    payloads = [data for data, _ in interface.calls]
    assert len(payloads) > 1
    assert all(len(p) <= MESHTASTIC_MAX_PAYLOAD_BYTES for p in payloads)
    assert [m for p in payloads for m in unpack_measurements(p)] == readings


@pytest.mark.parametrize("error", [
    FakeInterface.MeshInterfaceError("timed out"), FakeInterface.BLEError("write"),
    OSError("unplugged"), BrokenPipeError(),
])
def test_link_errors_are_retryable_and_say_the_outcome_is_unknown(error):
    with pytest.raises(TransportError, match="may have been sent") as caught:
        MeshtasticTransport(FakeInterface(error), channel=1).send(b"frame")
    assert caught.value.retryable is True
    assert caught.value.maybe_sent is True
    assert caught.value.__cause__ is error


def test_unexpected_library_exceptions_propagate():
    with pytest.raises(KeyError):
        MeshtasticTransport(FakeInterface(KeyError("bug")), channel=1).send(b"frame")


def refused(interface, match):
    with pytest.raises(TransportError, match=match) as caught:
        MeshtasticTransport(interface, channel=1).send(b"frame")
    assert interface.calls == []
    assert caught.value.maybe_sent is False
    return caught.value.retryable


def test_disconnected_or_failed_interface_is_refused():
    assert refused(FakeInterface(connected=False), "not connected") is True
    failed = FakeInterface()
    failed.failure = RuntimeError("lost")
    assert refused(failed, "not connected") is True


def test_interface_that_discards_packets_is_refused():
    silent = FakeInterface()
    silent.noProto = True
    assert refused(silent, "noProto") is False


@pytest.mark.parametrize("free, waiting", [(0, ()), (1, ("a",)), (2, ("a", "b"))])
def test_full_queue_is_refused_instead_of_blocking(free, waiting):
    assert refused(FakeInterface(free=free, waiting=waiting), "queue is full") is True


@pytest.mark.parametrize("free, waiting", [(1, ()), (2, ("a",)), (1, (False, False)), (None, ("a",))])
def test_queue_with_room_is_used(free, waiting):
    interface = FakeInterface(free=free, waiting=waiting)
    MeshtasticTransport(interface, channel=1).send(b"frame")
    assert len(interface.calls) == 1


def test_oversized_payload_is_a_permanent_failure():
    interface = FakeInterface()
    with pytest.raises(TransportError) as caught:
        MeshtasticTransport(interface, channel=1).send(b"x" * (MESHTASTIC_MAX_PAYLOAD_BYTES + 1))
    assert caught.value.retryable is False
    assert interface.calls == []


def test_invalid_setup_is_rejected():
    with pytest.raises(TypeError, match="channel"):
        MeshtasticTransport(FakeInterface())
    with pytest.raises(TransportContractError, match="sendData"):
        MeshtasticTransport(object(), channel=1)


@pytest.mark.parametrize("changes", [
    dict(channel=-1), dict(channel=8), dict(channel=True), dict(port=1), dict(port=255),
    dict(port=512), dict(name=" "),
])
def test_invalid_settings_are_rejected(changes):
    with pytest.raises(ValueError):
        MeshtasticTransport(FakeInterface(), **{"channel": 1, **changes})


@pytest.fixture
def real():
    """The real library with only its link to the radio replaced."""
    pytest.importorskip("meshtastic")
    from meshtastic.mesh_interface import MeshInterface

    class Recorder(MeshInterface):
        def __init__(self):
            super().__init__()
            self.written = []
            self.link_error = None

        def _sendToRadioImpl(self, toRadio):
            if self.link_error:
                raise self.link_error
            self.written.append(toRadio.SerializeToString())

    interface = Recorder()
    interface.isConnected.set()
    return interface


def test_real_library_builds_the_expected_packet(real):
    from meshtastic.protobuf import mesh_pb2

    payload = b"x" * MESHTASTIC_MAX_PAYLOAD_BYTES
    receipt = MeshtasticTransport(real, channel=2).send(payload)
    packet = mesh_pb2.ToRadio.FromString(real.written[0]).packet
    assert packet.to == 0xFFFFFFFF
    assert packet.channel == 2
    assert packet.want_ack is False
    assert packet.priority == 0
    assert packet.decoded.portnum == MESHTASTIC_PRIVATE_APP_PORT
    assert packet.decoded.payload == payload
    assert receipt.message_id == f"{packet.id:08x}"


def test_largest_frame_fits_the_radio_limit(real):
    """The firmware adds a bitfield, a 16 byte header and up to 12 bytes of tag."""
    from meshtastic.protobuf import mesh_pb2

    def on_air(size, tag):
        data = mesh_pb2.Data(portnum=MESHTASTIC_PRIVATE_APP_PORT, payload=b"x" * size, bitfield=1)
        return data.ByteSize() + 16 + tag

    assert on_air(MESHTASTIC_MAX_PAYLOAD_BYTES, 12) == 255
    assert on_air(233, 0) > 255


def test_real_library_errors_and_full_queue(real):
    from meshtastic.protobuf import mesh_pb2

    transport = MeshtasticTransport(real, channel=1)
    real.link_error = real.MeshInterfaceError("link")
    with pytest.raises(TransportError, match="may have been sent"):
        transport.send(b"frame")
    real.link_error = None
    real.queueStatus = mesh_pb2.QueueStatus(free=0, maxlen=16)
    with pytest.raises(TransportError, match="queue is full"):
        transport.send(b"frame")
    real.queueStatus = mesh_pb2.QueueStatus(free=16, maxlen=16)
    assert transport.send(b"frame").payload_bytes == 5
    assert len(real.written) == 1
