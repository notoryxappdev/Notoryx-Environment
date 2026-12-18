import asyncio
import threading
from types import SimpleNamespace

import pytest

from notoryx_environment.mesh_payload import unpack_measurements
from notoryx_environment.mesh_transport import (
    TransportContractError, TransportError, publish_measurements, validate_mesh_transport,
)
from notoryx_environment.meshcore_transport import (
    MESHCORE_DATA_TYPE_DEV, MESHCORE_MAX_PAYLOAD_BYTES, MeshCoreTransport,
)
from notoryx_environment.models import Measurement


@pytest.fixture
def loop():
    running = asyncio.new_event_loop()
    thread = threading.Thread(target=running.run_forever, daemon=True)
    thread.start()
    yield running
    running.call_soon_threadsafe(running.stop)
    thread.join(5)
    running.close()


def event(error=None):
    return SimpleNamespace(is_error=lambda: error is not None, payload=error or {})


class FakeClient:
    """Stands in for meshcore.MeshCore; each reply is an event or an exception."""

    def __init__(self, *replies, connected=True):
        self.commands = self
        self.is_connected = connected
        self.calls = []
        self.replies = list(replies)

    async def send_channel_data(self, chan, data_type, payload):
        self.calls.append((chan, data_type, payload))
        reply = self.replies.pop(0) if self.replies else event()
        if isinstance(reply, BaseException):
            raise reply
        return reply


def reading(index=0):
    return Measurement(f"weather-{index:02d}", "temperature", 20.0 + index, "C",
                       "2026-12-06T11:59:00Z")


def test_send_uses_the_chosen_channel_and_development_data_type(loop):
    client = FakeClient()
    receipt = MeshCoreTransport(client, loop, channel=3).send(b"frame")
    assert client.calls == [(3, MESHCORE_DATA_TYPE_DEV, b"frame")]
    assert (receipt.transport, receipt.payload_bytes, receipt.message_id) == ("meshcore", 5, None)


def test_published_readings_fit_and_decode(loop):
    client = FakeClient()
    transport = MeshCoreTransport(client, loop, channel=1, data_type=0x1234)
    validate_mesh_transport(transport)
    readings = [reading(i) for i in range(12)]
    assert publish_measurements(transport, readings).complete
    payloads = [call[2] for call in client.calls]
    assert len(payloads) > 1
    assert all(len(p) <= MESHCORE_MAX_PAYLOAD_BYTES for p in payloads)
    assert [m for p in payloads for m in unpack_measurements(p)] == readings


@pytest.mark.parametrize("code, retryable", [
    (1, False), (2, False), (3, True), (4, True), (5, False), (6, False), (99, False),
])
def test_radio_error_codes_are_classified(loop, code, retryable):
    transport = MeshCoreTransport(FakeClient(event({"error_code": code})), loop, channel=1)
    with pytest.raises(TransportError, match=f"error {code}") as caught:
        transport.send(b"frame")
    assert caught.value.retryable is retryable
    assert caught.value.maybe_sent is False


@pytest.mark.parametrize("reply", [
    event({"reason": "no_event_received"}), event({"error": "write failed"}),
    OSError("gone"), TimeoutError(), asyncio.CancelledError(),
])
def test_missing_replies_are_retryable_and_say_the_outcome_is_unknown(loop, reply):
    with pytest.raises(TransportError, match="may have been sent") as caught:
        MeshCoreTransport(FakeClient(reply), loop, channel=1).send(b"frame")
    assert caught.value.retryable is True
    assert caught.value.maybe_sent is True


def test_stalled_client_times_out_and_is_cancelled(loop):
    cancelled = threading.Event()

    class Stalled(FakeClient):
        async def send_channel_data(self, chan, data_type, payload):
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled.set()
                raise

    transport = MeshCoreTransport(Stalled(), loop, channel=1, reply_timeout_seconds=0.05)
    with pytest.raises(TransportError, match="may have been sent"):
        transport.send(b"frame")
    assert cancelled.wait(5)


def test_disconnected_radio_is_retryable_and_not_called(loop):
    client = FakeClient(connected=False)
    with pytest.raises(TransportError, match="not connected") as caught:
        MeshCoreTransport(client, loop, channel=1).send(b"frame")
    assert caught.value.retryable is True
    assert client.calls == []


def test_stopped_loop_fails_instead_of_hanging():
    stopped = asyncio.new_event_loop()
    try:
        with pytest.raises(TransportError, match="loop is not running"):
            MeshCoreTransport(FakeClient(), stopped, channel=1).send(b"frame")
    finally:
        stopped.close()


def test_calling_from_the_client_loop_is_refused():
    async def misuse():
        MeshCoreTransport(FakeClient(), asyncio.get_running_loop(), channel=1).send(b"frame")

    with pytest.raises(RuntimeError, match="deadlock"):
        asyncio.run(misuse())


def test_unexpected_client_exceptions_propagate(loop):
    with pytest.raises(KeyError):
        MeshCoreTransport(FakeClient(KeyError("bug")), loop, channel=1).send(b"frame")


def test_oversized_payload_is_a_permanent_failure(loop):
    client = FakeClient()
    with pytest.raises(TransportError) as caught:
        MeshCoreTransport(client, loop, channel=1).send(b"x" * (MESHCORE_MAX_PAYLOAD_BYTES + 1))
    assert caught.value.retryable is False
    assert client.calls == []


def test_channel_must_be_chosen(loop):
    with pytest.raises(TypeError, match="channel"):
        MeshCoreTransport(FakeClient(), loop)


@pytest.mark.parametrize("changes", [
    dict(channel=-1), dict(channel=256), dict(channel=True), dict(data_type=0),
    dict(data_type=0x10000), dict(reply_timeout_seconds=0),
    dict(reply_timeout_seconds=float("nan")), dict(name=" "),
])
def test_invalid_settings_are_rejected(loop, changes):
    with pytest.raises(ValueError):
        MeshCoreTransport(FakeClient(), loop, **{"channel": 1, **changes})


def test_invalid_collaborators_are_rejected(loop):
    with pytest.raises(TransportContractError, match="send_channel_data"):
        MeshCoreTransport(object(), loop, channel=1)
    with pytest.raises(TypeError, match="loop"):
        MeshCoreTransport(FakeClient(), None, channel=1)


@pytest.mark.parametrize("error, retryable", [(None, None), (2, False), (3, True)])
def test_real_meshcore_client_writes_the_expected_command(loop, error, retryable):
    """Run the real command code against a fake connection, without a radio."""
    pytest.importorskip("meshcore")
    from meshcore.commands import CommandHandler
    from meshcore.events import Event, EventDispatcher, EventType

    written = []

    async def build():
        dispatcher = EventDispatcher()
        await dispatcher.start()

        async def write(data):
            written.append(bytes(data))
            reply = (Event(EventType.OK, {}) if error is None
                     else Event(EventType.ERROR, {"error_code": error}))
            await dispatcher.dispatch(reply)

        commands = CommandHandler()
        commands.set_dispatcher(dispatcher)
        commands.set_connection(SimpleNamespace(send=write))
        return SimpleNamespace(commands=commands, is_connected=True), dispatcher

    client, dispatcher = asyncio.run_coroutine_threadsafe(build(), loop).result(5)
    transport = MeshCoreTransport(client, loop, channel=2)
    payload = b"x" * MESHCORE_MAX_PAYLOAD_BYTES
    try:
        if error is None:
            assert transport.send(payload).payload_bytes == MESHCORE_MAX_PAYLOAD_BYTES
        else:
            with pytest.raises(TransportError) as caught:
                transport.send(payload)
            assert caught.value.retryable is retryable
    finally:
        asyncio.run_coroutine_threadsafe(dispatcher.stop(), loop).result(5)
    # Command 62, channel 2, flood path marker, little-endian data type, payload.
    assert written == [b"\x3e\x02\xff\xff\xff" + payload]
