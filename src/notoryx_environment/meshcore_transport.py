"""MeshCore adapter that sends measurement frames as channel datagrams.

The adapter wraps an already connected ``MeshCore`` client from the optional
``meshcore`` package (``pip install notoryx-environment[meshcore]``). It does not
import that package, open connections, or configure channels.

Channel datagrams are not acknowledged. A receipt means the companion radio
queued the frame. It has not been tested on radio hardware.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import CancelledError
from math import isfinite
from threading import Lock
from typing import Any

from .mesh_transport import SendReceipt, TransportContractError, TransportError

# The companion firmware accepts 165 bytes of channel data; the Python client
# accepts 163. The smaller limit applies.
MESHCORE_MAX_PAYLOAD_BYTES = 163
# MeshCore's namespace for development. A registered value should replace it
# before any wide deployment.
MESHCORE_DATA_TYPE_DEV = 0xFFFF

_ERROR_NAMES = {
    1: "command not supported by this firmware",
    2: "channel not found on the radio",
    3: "send queue full",
    4: "radio in a bad state",
    5: "radio storage error",
    6: "radio rejected the arguments",
}
_RETRYABLE_CODES = {3, 4}


class MeshCoreTransport:
    """Send frames to one MeshCore channel through a connected companion radio.

    ``client`` must be running on ``loop`` in another thread, because ``send``
    blocks until the radio replies. ``channel`` has no default: channel 0 is
    normally the public channel, so the choice must be deliberate.

    Replies carry no request ID. Sends through one adapter are serialized, but
    other commands sent on the same client at the same time can be mistaken for
    this one's reply.
    """

    max_payload_bytes = MESHCORE_MAX_PAYLOAD_BYTES

    def __init__(
        self,
        client: Any,
        loop: asyncio.AbstractEventLoop,
        *,
        channel: int,
        data_type: int = MESHCORE_DATA_TYPE_DEV,
        reply_timeout_seconds: float = 30.0,
        name: str = "meshcore",
    ) -> None:
        if not callable(getattr(getattr(client, "commands", None), "send_channel_data", None)):
            raise TransportContractError("client must provide commands.send_channel_data")
        if not isinstance(loop, asyncio.AbstractEventLoop):
            raise TypeError("loop must be an asyncio event loop")
        if type(channel) is not int or not 0 <= channel <= 255:
            raise ValueError("channel must be an integer from 0 to 255")
        if type(data_type) is not int or not 1 <= data_type <= 0xFFFF:
            raise ValueError("data_type must be an integer from 1 to 65535")
        if (
            isinstance(reply_timeout_seconds, bool)
            or not isinstance(reply_timeout_seconds, (int, float))
            or not isfinite(reply_timeout_seconds)
            or reply_timeout_seconds <= 0
        ):
            raise ValueError("reply_timeout_seconds must be a positive finite number")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        self.name = name
        self._client = client
        self._loop = loop
        self._channel = channel
        self._data_type = data_type
        self._timeout = reply_timeout_seconds
        self._lock = Lock()

    def send(self, payload: bytes) -> SendReceipt:
        """Queue one frame on the radio, blocking until it answers."""
        if not isinstance(payload, bytes) or not payload:
            raise TypeError("payload must be non-empty bytes")
        if len(payload) > self.max_payload_bytes:
            raise TransportError("payload exceeds max_payload_bytes", retryable=False)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            raise RuntimeError("send would deadlock when called from the client's event loop")

        with self._lock:
            if not self._loop.is_running():
                raise TransportError("MeshCore event loop is not running", retryable=True)
            if not self._client.is_connected:
                raise TransportError("MeshCore radio is not connected", retryable=True)
            future = asyncio.run_coroutine_threadsafe(
                self._client.commands.send_channel_data(self._channel, self._data_type, payload),
                self._loop,
            )
            try:
                event = future.result(self._timeout)
            except (OSError, CancelledError) as exc:  # TimeoutError is an OSError.
                future.cancel()
                raise TransportError(
                    "no reply from the MeshCore radio; the frame may have been sent",
                    retryable=True,
                    maybe_sent=True,
                ) from exc
        if event.is_error():
            raise self._failure(event.payload)
        return SendReceipt(self.name, len(payload))

    @staticmethod
    def _failure(details: Any) -> TransportError:
        code = details.get("error_code") if isinstance(details, dict) else None
        if code is None:
            return TransportError(
                "no usable reply from the MeshCore radio; the frame may have been sent",
                retryable=True,
                maybe_sent=True,
            )
        reason = _ERROR_NAMES.get(code, "unknown error")
        return TransportError(
            f"MeshCore error {code}: {reason}", retryable=code in _RETRYABLE_CODES
        )
