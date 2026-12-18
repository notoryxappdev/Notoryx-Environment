"""Application acknowledgements for measurement frames.

Neither radio confirms that a broadcast reached a particular station, so a
receiving station answers with its own acknowledgement frame. It lists an
8 byte identifier for each measurement frame it received: the first 8 bytes of
the frame's SHA-256 digest. Receivers can also use these identifiers to
discard frames they have already stored, because a frame may be sent again.

Acknowledgement layout (version 1):

    magic     1 byte   0x41
    version   1 byte   1
    count     1 byte   number of identifiers, 1 to 255
    ids       count times 8 bytes

The magic differs from measurement frames, so ``unpack_measurements`` rejects
an acknowledgement and ``decode_ack`` rejects a measurement frame. Nothing in
this module sends or receives; the radio adapters only send today.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import datetime

from .mesh_delivery import FRAME_PREFIX
from .outbox import AlertOutbox

ACK_MAGIC = 0x41
ACK_VERSION = 1
ACK_HEADER_BYTES = 3
FRAME_ID_BYTES = 8
_MAX_IDS = 255


def frame_id(frame: bytes) -> bytes:
    """Return the 8 byte identifier of a measurement frame."""
    if not isinstance(frame, bytes) or not frame:
        raise TypeError("frame must be non-empty bytes")
    return hashlib.sha256(frame).digest()[:FRAME_ID_BYTES]


def is_ack(payload: bytes) -> bool:
    """Whether a received payload claims to be an acknowledgement frame."""
    return isinstance(payload, bytes) and payload[:1] == bytes([ACK_MAGIC])


def encode_acks(frame_ids: Iterable[bytes], *, max_bytes: int) -> list[bytes]:
    """Pack identifiers into as few acknowledgement frames as fit ``max_bytes``.

    Repeated identifiers are sent once, in first seen order.
    """
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
        raise TypeError("max_bytes must be an integer")
    if max_bytes < ACK_HEADER_BYTES + FRAME_ID_BYTES:
        raise ValueError(f"max_bytes must be at least {ACK_HEADER_BYTES + FRAME_ID_BYTES}")
    unique: dict[bytes, None] = {}
    for item in frame_ids:
        if not isinstance(item, bytes) or len(item) != FRAME_ID_BYTES:
            raise ValueError(f"frame ids must be {FRAME_ID_BYTES} bytes")
        unique.setdefault(item)
    per_frame = min(_MAX_IDS, (max_bytes - ACK_HEADER_BYTES) // FRAME_ID_BYTES)
    ids = list(unique)
    return [
        bytes([ACK_MAGIC, ACK_VERSION, len(chunk)]) + b"".join(chunk)
        for chunk in (ids[i:i + per_frame] for i in range(0, len(ids), per_frame))
    ]


def decode_ack(payload: bytes) -> tuple[bytes, ...]:
    """Return the identifiers in an acknowledgement frame, or raise ValueError."""
    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    if len(payload) < ACK_HEADER_BYTES or payload[0] != ACK_MAGIC:
        raise ValueError("not an acknowledgement frame")
    if payload[1] != ACK_VERSION:
        raise ValueError(f"unsupported acknowledgement version {payload[1]}")
    count = payload[2]
    if count == 0 or len(payload) != ACK_HEADER_BYTES + count * FRAME_ID_BYTES:
        raise ValueError("acknowledgement length does not match its count")
    body = payload[ACK_HEADER_BYTES:]
    return tuple(body[i:i + FRAME_ID_BYTES] for i in range(0, len(body), FRAME_ID_BYTES))


def apply_ack(
    outbox: AlertOutbox, payload: bytes, *, now: datetime | None = None
) -> list[int]:
    """Mark the frames an acknowledgement names as delivered.

    Returns the outbox IDs that were waiting and are now delivered. Unknown or
    already delivered identifiers are ignored, so applying an acknowledgement
    twice is harmless. Acknowledgements are not authenticated: anyone on the
    channel who saw a frame can acknowledge it.
    """
    if not isinstance(outbox, AlertOutbox):
        raise TypeError("outbox must be an AlertOutbox")
    confirmed: list[int] = []
    for item in decode_ack(payload):
        confirmed.extend(
            outbox.acknowledge_key_prefix(FRAME_PREFIX + item.hex(), delivered_at=now)
        )
    return confirmed
