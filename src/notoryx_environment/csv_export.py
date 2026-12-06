"""Stable CSV export for measurement history."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, TextIO

from .models import Measurement

COLUMNS = (
    "sensor_id", "metric", "value", "unit", "observed_at",
    "quality", "calibration_id",
)


def _spreadsheet_safe(value: str) -> str:
    """Neutralize formula-leading text when producing spreadsheet-facing CSV."""
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def write_measurements_csv(
    measurements: Iterable[Measurement],
    destination: str | Path | TextIO,
    *,
    spreadsheet_safe: bool = False,
) -> int:
    """Write measurements with a fixed header and return the number of rows.

    Pass a text stream to control encoding/newline behavior. For filesystem
    paths, UTF-8 and newline='' are used. Spreadsheet formula neutralization
    is opt-in so machine-to-machine exports preserve original field values.
    """
    def write(stream: TextIO) -> int:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        count = 0
        for item in measurements:
            text_fields = (
                item.sensor_id, item.metric, item.unit, item.observed_at,
                item.quality.value, item.calibration_id or "",
            )
            if spreadsheet_safe:
                text_fields = tuple(_spreadsheet_safe(value) for value in text_fields)
            writer.writerow((
                text_fields[0], text_fields[1], repr(float(item.value)),
                text_fields[2], text_fields[3], text_fields[4], text_fields[5],
            ))
            count += 1
        return count

    if hasattr(destination, "write"):
        return write(destination)  # type: ignore[arg-type]
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        return write(stream)
