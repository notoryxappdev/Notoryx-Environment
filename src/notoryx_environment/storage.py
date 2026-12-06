"""Small, dependency-free SQLite store for offline measurement retention."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import Measurement, Quality


class MeasurementStore:
    """Persist measurements locally with a short-lived connection per operation."""

    def __init__(self, database: str | Path) -> None:
        raw_path = str(database)
        if raw_path == ":memory:":
            raise ValueError("use a file-backed database for connection-safe persistence")
        self.database = str(Path(raw_path).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sensor_id TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    value REAL NOT NULL,
                    unit TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    quality TEXT NOT NULL,
                    calibration_id TEXT
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_measurements_sensor_metric_time "
                "ON measurements(sensor_id, metric, observed_at DESC)"
            )

    def save(self, measurement: Measurement) -> int:
        """Save one measurement and return its local row identifier."""
        with self._connection() as connection:
            cursor = connection.execute(
                """INSERT INTO measurements
                (sensor_id, metric, value, unit, observed_at, quality, calibration_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    measurement.sensor_id,
                    measurement.metric,
                    measurement.value,
                    measurement.unit,
                    measurement.observed_at,
                    measurement.quality.value,
                    measurement.calibration_id,
                ),
            )
            return int(cursor.lastrowid)

    def latest(self, sensor_id: str, metric: str) -> Measurement | None:
        """Return the newest stored reading for a sensor/metric pair."""
        with self._connection() as connection:
            row = connection.execute(
                """SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id
                FROM measurements WHERE sensor_id = ? AND metric = ?
                ORDER BY observed_at DESC, id DESC LIMIT 1""",
                (sensor_id, metric),
            ).fetchone()
        return self._to_measurement(row) if row is not None else None

    def list_measurements(
        self, sensor_id: str | None = None, limit: int = 100
    ) -> list[Measurement]:
        """Return newest readings first, optionally filtered by sensor."""
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        query = (
            "SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id "
            "FROM measurements"
        )
        parameters: tuple[object, ...] = ()
        if sensor_id is not None:
            query += " WHERE sensor_id = ?"
            parameters = (sensor_id,)
        query += " ORDER BY observed_at DESC, id DESC LIMIT ?"
        parameters += (limit,)
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._to_measurement(row) for row in rows]

    @staticmethod
    def _to_measurement(row: sqlite3.Row) -> Measurement:
        return Measurement(
            sensor_id=row["sensor_id"],
            metric=row["metric"],
            value=row["value"],
            unit=row["unit"],
            observed_at=row["observed_at"],
            quality=Quality(row["quality"]),
            calibration_id=row["calibration_id"],
        )
