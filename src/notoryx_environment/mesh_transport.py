"""Injectable transport interface for sending measurement frames over a mesh.

Core code depends only on the ``MeshTransport`` protocol. Radio libraries stay
inside adapters that implement it. ``InMemoryMeshTransport`` is a test double
and never touches a radio.

A receipt means a transport accepted a frame for sending. It does not mean the
frame was transmitted, received, or acknowledged by another node.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from .mesh_payload import FRAME_HEADER_BYTES, pack_measurements
from .models import Measurement


class TransportError(Exception):
    """An expected send failure reported by a transport adapter.

    ``retryable`` is true when the same frame may succeed later, such as when
    a radio is busy or disconnected, and false when it never will.
    ``maybe_sent`` is true when the frame may have reached the radio despite the
    failure, so sending it again can duplicate it.
    """

    def __init__(self, message: str, *, retryable: bool, maybe_sent: bool = False) -> None:
        if not isinstance(retryable, bool):
            raise TypeError("retryable must be a boolean")
        if not isinstance(maybe_sent, bool):
            raise TypeError("maybe_sent must be a boolean")
        super().__init__(message)
        self.retryable = retryable
        self.maybe_sent = maybe_sent


class TransportContractError(ValueError):
    """Raised when an object does not satisfy the ``MeshTransport`` contract."""


@dataclass(frozen=True)
class SendReceipt:
    """Proof that a transport accepted one frame, not that it was delivered."""

    transport: str
    payload_bytes: int
    message_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.transport, str) or not self.transport.strip():
            raise ValueError("transport must be a non-empty string")
        if type(self.payload_bytes) is not int or self.payload_bytes < 1:
            raise ValueError("payload_bytes must be a positive integer")
        if self.message_id is not None and (
            not isinstance(self.message_id, str) or not self.message_id.strip()
        ):
            raise ValueError("message_id must be a non-empty string or None")


class MeshTransport(Protocol):
    """Minimal interface implemented by mesh adapters and test doubles."""

    @property
    def name(self) -> str:
        """Stable, non-empty name used in receipts and logs."""
        ...

    @property
    def max_payload_bytes(self) -> int:
        """Largest frame that ``send`` accepts, in bytes."""
        ...

    def send(self, payload: bytes) -> SendReceipt:
        """Hand one frame to the mesh, raising ``TransportError`` on failure.

        Adapters translate their library's expected errors to
        ``TransportError``. Any other exception is treated as a bug.
        """
        ...


def validate_mesh_transport(transport: object) -> None:
    """Check a transport's shape without sending anything."""
    name = getattr(transport, "name", None)
    if not isinstance(name, str) or not name.strip():
        raise TransportContractError("transport must expose a non-empty name")
    limit = getattr(transport, "max_payload_bytes", None)
    if type(limit) is not int or limit <= FRAME_HEADER_BYTES:
        raise TransportContractError(
            f"max_payload_bytes must be an integer greater than {FRAME_HEADER_BYTES}"
        )
    if not callable(getattr(transport, "send", None)):
        raise TransportContractError("transport must provide a callable send(payload) method")


@dataclass(frozen=True)
class PublishReport:
    """Outcome of one publish call, in the order the readings were supplied.

    ``sent`` readings were in frames the transport accepted. ``withheld``
    readings were never offered because their quality is not publishable.
    ``unsent`` readings were in the failed frame or after it. A failed frame may
    still have reached the radio, so sending ``unsent`` again can duplicate it;
    ``error.maybe_sent`` says whether that is possible.
    """

    receipts: tuple[SendReceipt, ...]
    sent: tuple[Measurement, ...]
    withheld: tuple[Measurement, ...]
    unsent: tuple[Measurement, ...]
    error: TransportError | None = None

    @property
    def complete(self) -> bool:
        """Whether every publishable reading was accepted by the transport."""
        return self.error is None


def publish_measurements(
    transport: MeshTransport, measurements: Iterable[Measurement]
) -> PublishReport:
    """Pack publishable readings and send them in order, stopping at a failure.

    All readings are encoded before the first send, so an invalid or oversized
    reading raises without transmitting anything. This function does not
    retry, pace, or persist; those belong to the layers above it.
    """
    validate_mesh_transport(transport)
    publishable: list[Measurement] = []
    withheld: list[Measurement] = []
    for measurement in measurements:
        if not isinstance(measurement, Measurement):
            raise TypeError("measurements must contain only Measurement values")
        (publishable if measurement.is_publishable() else withheld).append(measurement)

    frames = pack_measurements(publishable, max_bytes=transport.max_payload_bytes)
    receipts: list[SendReceipt] = []
    sent_count = 0
    error: TransportError | None = None
    for frame in frames:
        try:
            receipt = transport.send(frame)
        except TransportError as exc:
            error = exc
            break
        if not isinstance(receipt, SendReceipt):
            raise TransportContractError("transport.send must return a SendReceipt")
        receipts.append(receipt)
        sent_count += frame[2]  # Record count from the frame header.
    return PublishReport(
        tuple(receipts),
        tuple(publishable[:sent_count]),
        tuple(withheld),
        tuple(publishable[sent_count:]),
        error,
    )


class InMemoryMeshTransport:
    """Deterministic transport for tests that records frames in ``sent``."""

    def __init__(self, *, max_payload_bytes: int, name: str = "memory") -> None:
        self.name = name
        self.max_payload_bytes = max_payload_bytes
        self.sent: list[bytes] = []
        self._outcomes: deque[TransportError | None] = deque()
        validate_mesh_transport(self)

    def queue_outcomes(self, *outcomes: TransportError | None) -> None:
        """Script upcoming sends: an error fails that send, ``None`` accepts it."""
        for outcome in outcomes:
            if outcome is not None and not isinstance(outcome, TransportError):
                raise TypeError("outcomes must be TransportError or None")
        self._outcomes.extend(outcomes)

    def send(self, payload: bytes) -> SendReceipt:
        """Record a frame, or raise the next scripted failure."""
        if not isinstance(payload, bytes) or not payload:
            raise TypeError("payload must be non-empty bytes")
        if len(payload) > self.max_payload_bytes:
            raise TransportError("payload exceeds max_payload_bytes", retryable=False)
        outcome = self._outcomes.popleft() if self._outcomes else None
        if outcome is not None:
            raise outcome
        self.sent.append(payload)
        return SendReceipt(self.name, len(payload), f"{self.name}-{len(self.sent)}")
