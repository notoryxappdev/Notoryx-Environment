"""Explicit unit conversions for common environmental measurements."""
from __future__ import annotations

from math import isfinite

# Each unit maps to (dimension, multiplier-to-base, additive-offset-to-base).
# Base units: Celsius, pascal, metre, metre/second.
_UNITS: dict[str, tuple[str, float, float]] = {
    "C": ("temperature", 1.0, 0.0),
    "°C": ("temperature", 1.0, 0.0),
    "F": ("temperature", 5.0 / 9.0, -32.0 * 5.0 / 9.0),
    "°F": ("temperature", 5.0 / 9.0, -32.0 * 5.0 / 9.0),
    "K": ("temperature", 1.0, -273.15),
    "Pa": ("pressure", 1.0, 0.0),
    "kPa": ("pressure", 1000.0, 0.0),
    "hPa": ("pressure", 100.0, 0.0),
    "bar": ("pressure", 100000.0, 0.0),
    "m": ("length", 1.0, 0.0),
    "cm": ("length", 0.01, 0.0),
    "mm": ("length", 0.001, 0.0),
    "ft": ("length", 0.3048, 0.0),
    "m/s": ("speed", 1.0, 0.0),
    "km/h": ("speed", 1.0 / 3.6, 0.0),
    "mph": ("speed", 0.44704, 0.0),
}


def convert_value(value: float, from_unit: str, to_unit: str) -> float:
    """Convert between explicitly supported units of the same dimension."""
    if not isfinite(value):
        raise ValueError("value must be finite")
    try:
        source_dimension, source_scale, source_offset = _UNITS[from_unit]
        target_dimension, target_scale, target_offset = _UNITS[to_unit]
    except KeyError as exc:
        raise ValueError(f"unsupported unit: {exc.args[0]}") from exc
    if source_dimension != target_dimension:
        raise ValueError("units must belong to the same dimension")
    base_value = value * source_scale + source_offset
    result = (base_value - target_offset) / target_scale
    if not isfinite(result):
        raise ValueError("converted value must be finite")
    return result


def supported_units() -> dict[str, tuple[str, ...]]:
    """Return supported unit symbols grouped by dimension."""
    grouped: dict[str, list[str]] = {}
    for symbol, (dimension, _, _) in _UNITS.items():
        grouped.setdefault(dimension, []).append(symbol)
    return {dimension: tuple(symbols) for dimension, symbols in grouped.items()}
