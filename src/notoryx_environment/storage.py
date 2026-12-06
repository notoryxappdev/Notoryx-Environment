"""Small, dependency-free SQLite store for offline measurement retention."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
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
        self,
        sensor_id: str | None = None,
        limit: int = 100,
        *,
        metric: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Measurement]:
        """Return newest readings, with optional sensor, metric, and time filters.

        Time bounds must be timezone-aware. When a time bound is supplied,
        comparisons use parsed instants, including differing UTC offsets.
        Unbounded history retains the store's legacy timestamp ordering.
        """
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        for name, bound in (("start", start), ("end", end)):
            if bound is not None and (bound.tzinfo is None or bound.utcoffset() is None):
                raise ValueError(f"{name} must include a timezone")
        if start is not None and end is not None and start > end:
            raise ValueError("start cannot be later than end")
        query = (
            "SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id, id "
            "FROM measurements"
        )
        clauses: list[str] = []
        parameters: list[object] = []
        if sensor_id is not None:
            clauses.append("sensor_id = ?")
            parameters.append(sensor_id)
        if metric is not None:
            clauses.append("metric = ?")
            parameters.append(metric)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        if start is None and end is None:
            query += " ORDER BY observed_at DESC, id DESC LIMIT ?"
            parameters.append(limit)
            with self._connection() as connection:
                rows = connection.execute(query, tuple(parameters)).fetchall()
            return [self._to_measurement(row) for row in rows]
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        filtered: list[tuple[datetime, int, Measurement]] = []
        for row in rows:
            try:
                instant = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
            except (AttributeError, ValueError) as exc:
                raise ValueError("stored observed_at must be valid ISO 8601") from exc
            if instant.tzinfo is None or instant.utcoffset() is None:
                raise ValueError("stored observed_at must include a timezone")
            if start is not None and instant < start:
                continue
            if end is not None and instant > end:
                continue
            filtered.append((instant.astimezone(timezone.utc), int(row["id"]), self._to_measurement(row)))
        filtered.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in filtered[:limit]]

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

    def prune_before(
        self,
        cutoff: datetime,
        *,
        sensor_id: str | None = None,
        quality: Quality | None = None,
    ) -> int:
        """Delete readings older than an aware cutoff and return the row count.

        Stored timestamps are parsed as ISO 8601 values and compared as aware
        datetimes, so offsets are handled correctly rather than relying on
        lexicographic string ordering. A malformed or naive stored timestamp
        aborts the operation before any rows are deleted.
        """
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("cutoff must include a timezone")
        query = "SELECT id, observed_at FROM measurements"
        clauses: list[str] = []
        parameters: list[object] = []
        if sensor_id is not None:
            clauses.append("sensor_id = ?")
            parameters.append(sensor_id)
        if quality is not None:
            clauses.append("quality = ?")
            parameters.append(quality.value)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
            expired_ids: list[int] = []
            for row in rows:
                try:
                    observed_at = datetime.fromisoformat(
                        row["observed_at"].replace("Z", "+00:00")
                    )
                except (AttributeError, ValueError) as exc:
                    raise ValueError("stored observed_at must be valid ISO 8601") from exc
                if observed_at.tzinfo is None or observed_at.utcoffset() is None:
                    raise ValueError("stored observed_at must include a timezone")
                if observed_at < cutoff:
                    expired_ids.append(int(row["id"]))
            if not expired_ids:
                return 0
            deleted = 0
            for offset in range(0, len(expired_ids), 500):
                batch = expired_ids[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch)
                cursor = connection.execute(
                    f"DELETE FROM measurements WHERE id IN ({placeholders})",
                    tuple(batch),
                )
                deleted += int(cursor.rowcount)
            return deleted
