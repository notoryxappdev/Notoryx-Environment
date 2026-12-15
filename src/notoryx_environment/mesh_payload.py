"""Compact, size-bounded binary frames for sending measurements over a mesh.

Mesh radios carry very small packets, so measurements are packed into a
binary frame that never exceeds a caller-supplied byte budget. The budget is
always explicit: this module does not assume the packet size of any radio
firmware, and no payload size here has been verified on radio hardware.

Frame layout (version 1, big-endian):

    magic        1 byte   0x4E
    version      1 byte   1
    count        1 byte   number of records, 1 to 255
    records      count times:
        flags          1 byte   bits 0-1 quality code, bit 2 calibration present
        observed_at    4 bytes  unsigned whole seconds since 1970-01-01 UTC
        value          8 bytes  IEEE 754 double, finite
        sensor_id      1 byte length + UTF-8
        metric         1 byte length + UTF-8
        unit           1 byte length + UTF-8
        calibration_id 1 byte length + UTF-8, only when bit 2 is set

Decoded timestamps are normalized to ``YYYY-MM-DDTHH:MM:SSZ``. Fractional
seconds are rejected rather than silently dropped.
"""
from __future__ import annotations

import struct
from collections.abc import Iterable
from datetime import datetime, timezone
from math import isfinite

from .models import Measurement, Quality

FRAME_MAGIC = 0x4E
FRAME_VERSION = 1
FRAME_HEADER_BYTES = 3
MAX_RECORDS_PER_FRAME = 255

_QUALITY_CODES = {
    Quality.VALID: 0,
    Quality.STALE: 1,
    Quality.OUT_OF_RANGE: 2,
    Quality.SENSOR_FAULT: 3,
}
_QUALITIES = {code: quality for quality, code in _QUALITY_CODES.items()}
_CALIBRATION_FLAG = 0b100
_KNOWN_FLAGS = 0b111
_FIXED = struct.Struct(">BId")
_MAX_EPOCH = 2**32 - 1


class PayloadTooLargeError(ValueError):
    """Raised when a single measurement cannot fit within the byte budget."""


def _check_budget(max_bytes: int) -> None:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
        raise TypeError("max_bytes must be an integer")
    if max_bytes <= FRAME_HEADER_BYTES:
        raise ValueError(f"max_bytes must be greater than {FRAME_HEADER_BYTES}")


def _encode_text(field: str, text: str | None) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{field} must be a non-empty string")
    raw = text.encode("utf-8")
    if len(raw) > 255:
        raise ValueError(f"{field} must be at most 255 UTF-8 bytes")
    return bytes([len(raw)]) + raw


def _encode_timestamp(observed_at: str) -> int:
    try:
        parsed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("observed_at must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("observed_at must include a timezone offset")
    if parsed.microsecond:
        raise ValueError("observed_at must be whole seconds for mesh payloads")
    seconds = int(parsed.timestamp())
    if not 0 <= seconds <= _MAX_EPOCH:
        raise ValueError("observed_at is outside the mesh payload time range")
    return seconds


def encode_record(measurement: Measurement) -> bytes:
    """Encode one measurement as a frame record, without the frame header."""
    if not isinstance(measurement, Measurement):
        raise TypeError("measurement must be a Measurement")
    value = measurement.value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("value must be a finite number")
    flags = _QUALITY_CODES[Quality(measurement.quality)]
    calibration = b""
    if measurement.calibration_id is not None:
        flags |= _CALIBRATION_FLAG
        calibration = _encode_text("calibration_id", measurement.calibration_id)
    return (
        _FIXED.pack(flags, _encode_timestamp(measurement.observed_at), float(value))
        + _encode_text("sensor_id", measurement.sensor_id)
        + _encode_text("metric", measurement.metric)
        + _encode_text("unit", measurement.unit)
        + calibration
    )


def _frame(records: list[bytes]) -> bytes:
    return bytes([FRAME_MAGIC, FRAME_VERSION, len(records)]) + b"".join(records)


def encode_measurement(measurement: Measurement, *, max_bytes: int) -> bytes:
    """Encode one measurement as a frame, refusing to exceed ``max_bytes``."""
    _check_budget(max_bytes)
    record = encode_record(measurement)
    if FRAME_HEADER_BYTES + len(record) > max_bytes:
        raise PayloadTooLargeError(
            f"measurement needs {FRAME_HEADER_BYTES + len(record)} bytes, budget is {max_bytes}"
        )
    return _frame([record])


def pack_measurements(measurements: Iterable[Measurement], *, max_bytes: int) -> list[bytes]:
    """Pack measurements in order into as few frames as fit within ``max_bytes``.

    Every returned frame is at most ``max_bytes`` long. A measurement that
    cannot fit in a frame on its own raises ``PayloadTooLargeError`` and no
    frames are returned, so callers never send a partial batch by accident.
    """
    _check_budget(max_bytes)
    frames: list[bytes] = []
    current: list[bytes] = []
    size = FRAME_HEADER_BYTES
    for index, measurement in enumerate(measurements):
        record = encode_record(measurement)
        if FRAME_HEADER_BYTES + len(record) > max_bytes:
            raise PayloadTooLargeError(
                f"measurement {index} needs {FRAME_HEADER_BYTES + len(record)} bytes, "
                f"budget is {max_bytes}"
            )
        if current and (size + len(record) > max_bytes or len(current) == MAX_RECORDS_PER_FRAME):
            frames.append(_frame(current))
            current, size = [], FRAME_HEADER_BYTES
        current.append(record)
        size += len(record)
    if current:
        frames.append(_frame(current))
    return frames


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def take(self, length: int) -> bytes:
        end = self.offset + length
        if end > len(self.data):
            raise ValueError("mesh payload is truncated")
        chunk = self.data[self.offset:end]
        self.offset = end
        return chunk

    def text(self, field: str) -> str:
        length = self.take(1)[0]
        try:
            text = self.take(length).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{field} is not valid UTF-8") from exc
        if not text.strip():
            raise ValueError(f"{field} must be a non-empty string")
        return text


def unpack_measurements(payload: bytes) -> list[Measurement]:
    """Decode and validate a frame produced by ``pack_measurements``."""
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise TypeError("payload must be bytes")
    reader = _Reader(bytes(payload))
    magic, version, count = reader.take(FRAME_HEADER_BYTES)
    if magic != FRAME_MAGIC:
        raise ValueError("not a NOTORYX ENVIRONMENT mesh payload")
    if version != FRAME_VERSION:
        raise ValueError(f"unsupported mesh payload version: {version}")
    if count == 0:
        raise ValueError("mesh payload has no records")
    measurements = []
    for _ in range(count):
        flags, seconds, value = _FIXED.unpack(reader.take(_FIXED.size))
        if flags & ~_KNOWN_FLAGS:
            raise ValueError("mesh payload record has unknown flags")
        if not isfinite(value):
            raise ValueError("value must be finite")
        sensor_id = reader.text("sensor_id")
        metric = reader.text("metric")
        unit = reader.text("unit")
        calibration_id = reader.text("calibration_id") if flags & _CALIBRATION_FLAG else None
        observed_at = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        measurements.append(Measurement(sensor_id, metric, value, unit, observed_at,
                                        _QUALITIES[flags & 0b11], calibration_id))
    if reader.offset != len(reader.data):
        raise ValueError("mesh payload has trailing bytes")
    return measurements
