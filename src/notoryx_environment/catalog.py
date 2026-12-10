"""Local SQLite persistence for hardware-independent sensor descriptors."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator

from .descriptors import SensorDescriptor


class SensorCatalog:
    """Store and retrieve sensor inventory metadata independently of readings."""

    def __init__(self, database: str | Path) -> None:
        raw_path = str(database)
        if raw_path == ":memory:":
            raise ValueError("use a file-backed database for connection-safe persistence")
        self.database = str(Path(raw_path).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS sensor_catalog (
                    sensor_id TEXT PRIMARY KEY,
                    descriptor_json TEXT NOT NULL
                )"""
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def upsert(self, descriptor: SensorDescriptor) -> None:
        """Insert a descriptor or replace the existing record for its sensor ID."""
        payload = json.dumps(
            {
                "sensor_id": descriptor.sensor_id,
                "display_name": descriptor.display_name,
                "metrics": list(descriptor.metrics),
                "units": list(descriptor.units),
                "hardware_family": descriptor.hardware_family,
                "firmware_version": descriptor.firmware_version,
                "location_label": descriptor.location_label,
                "tags": list(descriptor.tags),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO sensor_catalog (sensor_id, descriptor_json)
                VALUES (?, ?)
                ON CONFLICT(sensor_id) DO UPDATE SET descriptor_json = excluded.descriptor_json""",
                (descriptor.sensor_id, payload),
            )

    def get(self, sensor_id: str) -> SensorDescriptor | None:
        """Return one descriptor, or None when the sensor is not registered."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT descriptor_json FROM sensor_catalog WHERE sensor_id = ?",
                (sensor_id,),
            ).fetchone()
        return self._decode(row["descriptor_json"]) if row is not None else None

    def list_sensors(self) -> list[SensorDescriptor]:
        """Return the inventory in stable sensor-ID order."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT descriptor_json FROM sensor_catalog ORDER BY sensor_id"
            ).fetchall()
        return [self._decode(row["descriptor_json"]) for row in rows]

    def remove(self, sensor_id: str) -> bool:
        """Remove one inventory record and report whether it existed."""
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM sensor_catalog WHERE sensor_id = ?", (sensor_id,)
            )
            return cursor.rowcount > 0

    @staticmethod
    def _decode(payload: str) -> SensorDescriptor:
        data = json.loads(payload)
        return SensorDescriptor(
            sensor_id=data["sensor_id"],
            display_name=data["display_name"],
            metrics=tuple(data["metrics"]),
            units=tuple(data["units"]),
            hardware_family=data["hardware_family"],
            firmware_version=data["firmware_version"],
            location_label=data["location_label"],
            tags=tuple(data["tags"]),
        )
