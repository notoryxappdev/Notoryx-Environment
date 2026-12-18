"""Meshtastic adapter that broadcasts measurement frames on one channel.

The adapter wraps an already connected interface from the optional
``meshtastic`` package (``pip install notoryx-environment[meshtastic]``), such as
``SerialInterface``, ``TCPInterface`` or ``BLEInterface``. It does not import that
package, open connections, or configure channels.

Broadcasts are sent without requesting acknowledgements. A receipt means the
frame was handed to the radio. It has not been tested on radio hardware.
"""
from __future__ import annotations

from threading import Lock
from typing import Any

from .mesh_transport import SendReceipt, TransportContractError, TransportError

# The Python library accepts 233 bytes, but the firmware adds a 2 byte field
# before its 255 byte radio limit, so 232 and 233 are dropped by the radio.
# Authenticated channels in newer firmware need 12 bytes more: 231 - 12 = 219.
MESHTASTIC_MAX_PAYLOAD_BYTES = 219
# Meshtastic's port for private applications.
MESHTASTIC_PRIVATE_APP_PORT = 256
_BROADCAST = "^all"


class MeshtasticTransport:
    """Broadcast frames on one channel through a connected Meshtastic radio.

    ``channel`` has no default: channel 0 is the primary channel, which is often
    shared with other people, so the choice must be deliberate. The hop limit
    and priority are left to the radio.

    The radio reports some failures, such as a disabled channel, only after the
    send has returned. Those are not detected here.
    """

    max_payload_bytes = MESHTASTIC_MAX_PAYLOAD_BYTES

    def __init__(
        self,
        interface: Any,
        *,
        channel: int,
        port: int = MESHTASTIC_PRIVATE_APP_PORT,
        name: str = "meshtastic",
    ) -> None:
        if not callable(getattr(interface, "sendData", None)):
            raise TransportContractError("interface must provide sendData")
        if type(channel) is not int or not 0 <= channel <= 7:
            raise ValueError("channel must be an integer from 0 to 7")
        if type(port) is not int or not 256 <= port <= 511:
            raise ValueError("port must be an integer from 256 to 511")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        self.name = name
        self._interface = interface
        self._channel = channel
        self._port = port
        # Library errors are nested in the interface classes, so they can be
        # recognized without importing the package. Serial errors are OSErrors.
        self._errors = (OSError,) + tuple(
            error
            for error in (
                getattr(interface, "MeshInterfaceError", None),
                getattr(interface, "BLEError", None),
            )
            if isinstance(error, type) and issubclass(error, Exception)
        )
        self._lock = Lock()

    def send(self, payload: bytes) -> SendReceipt:
        """Hand one frame to the radio."""
        if not isinstance(payload, bytes) or not payload:
            raise TypeError("payload must be non-empty bytes")
        if len(payload) > self.max_payload_bytes:
            raise TransportError("payload exceeds max_payload_bytes", retryable=False)
        with self._lock:
            self._check_ready()
            try:
                packet = self._interface.sendData(
                    payload,
                    destinationId=_BROADCAST,
                    portNum=self._port,
                    wantAck=False,
                    channelIndex=self._channel,
                    priority=None,
                )
            except self._errors as exc:
                raise TransportError(
                    "the Meshtastic link failed; the frame may have been sent",
                    retryable=True,
                    maybe_sent=True,
                ) from exc
        return SendReceipt(self.name, len(payload), f"{packet.id:08x}")

    def _check_ready(self) -> None:
        """Refuse states in which the library would block or discard the frame."""
        interface = self._interface
        if interface.noProto:
            raise TransportError(
                "the Meshtastic interface was opened with noProto and cannot send",
                retryable=False,
            )
        if interface.failure is not None or not interface.isConnected.is_set():
            raise TransportError("Meshtastic radio is not connected", retryable=True)
        # sendData first resends frames the radio has not confirmed, and waits
        # without a time limit when the radio's queue has no room for them all.
        status = interface.queueStatus
        waiting = sum(1 for frame in list(interface.queue.values()) if frame)
        if status is not None and status.free <= waiting:
            raise TransportError("Meshtastic send queue is full", retryable=True)
