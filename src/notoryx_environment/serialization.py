"""Versioned JSON serialization for portable measurement exchange."""
from __future__ import annotations
import json
from collections.abc import Mapping
from math import isfinite
from typing import Any
from .models import Measurement, Quality

SCHEMA_VERSION = 1
_FIELDS = {"schema_version", "sensor_id", "metric", "value", "unit",
           "observed_at", "quality", "calibration_id"}

def measurement_to_dict(measurement: Measurement) -> dict[str, Any]:
    """Convert a measurement to the stable version-1 JSON-compatible shape."""
    if not isinstance(measurement, Measurement):
        raise TypeError("measurement must be a Measurement")
    return {"schema_version": SCHEMA_VERSION, "sensor_id": measurement.sensor_id,
            "metric": measurement.metric, "value": measurement.value,
            "unit": measurement.unit, "observed_at": measurement.observed_at,
            "quality": measurement.quality.value, "calibration_id": measurement.calibration_id}

def measurement_from_dict(payload: Mapping[str, Any]) -> Measurement:
    """Validate and decode a versioned measurement object."""
    if not isinstance(payload, Mapping):
        raise TypeError("measurement payload must be a mapping")
    unknown, missing = set(payload) - _FIELDS, _FIELDS - set(payload)
    if unknown:
        raise ValueError(f"unknown measurement fields: {sorted(unknown)}")
    if missing:
        raise ValueError(f"missing measurement fields: {sorted(missing)}")
    version = payload["schema_version"]
    if type(version) is not int or version != SCHEMA_VERSION:
        raise ValueError(f"unsupported measurement schema version: {version!r}")
    for field in ("sensor_id", "metric", "unit", "observed_at"):
        if not isinstance(payload[field], str) or not payload[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    value = payload["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("value must be a number")
    numeric_value = float(value)
    if not isfinite(numeric_value):
        raise ValueError("value must be finite")
    calibration_id = payload["calibration_id"]
    if calibration_id is not None and not isinstance(calibration_id, str):
        raise ValueError("calibration_id must be a string or null")
    try:
        quality = Quality(payload["quality"])
    except (TypeError, ValueError):
        raise ValueError(f"unsupported measurement quality: {payload['quality']!r}") from None
    return Measurement(payload["sensor_id"], payload["metric"], numeric_value,
                       payload["unit"], payload["observed_at"], quality, calibration_id)

def dumps_measurement(measurement: Measurement) -> str:
    """Serialize a measurement as deterministic compact JSON."""
    return json.dumps(measurement_to_dict(measurement), separators=(",", ":"),
                      sort_keys=True, allow_nan=False)

def loads_measurement(document: str) -> Measurement:
    """Parse JSON and validate it against the supported measurement schema."""
    try:
        payload = json.loads(document)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid measurement JSON") from exc
    return measurement_from_dict(payload)


# JSON Lines helpers are intentionally streaming: callers can process large histories
# without materializing a complete export or import in memory.
from collections.abc import Iterable, Iterator


def iter_measurement_jsonl(measurements: Iterable[Measurement]) -> Iterator[str]:
    """Yield one deterministic JSON document per measurement, without buffering."""
    for measurement in measurements:
        yield dumps_measurement(measurement)


def load_measurements_jsonl(lines: Iterable[str]) -> Iterator[Measurement]:
    """Decode non-empty JSONL lines lazily and report malformed source line numbers."""
    for line_number, line in enumerate(lines, start=1):
        if not isinstance(line, str):
            raise ValueError(f"invalid measurement JSONL at line {line_number}: line must be text")
        if not line.strip():
            continue
        try:
            yield loads_measurement(line)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid measurement JSONL at line {line_number}: {exc}") from exc
