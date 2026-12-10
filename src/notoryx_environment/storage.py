"""Small, dependency-free SQLite store for offline measurement retention."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import Measurement, Quality
from .migrations import apply_migrations


@dataclass(frozen=True)
class MeasurementCursor:
    """Opaque keyset position based on the final row of a previous page."""
    observed_at: str
    row_id: int


@dataclass(frozen=True)
class MeasurementPage:
    """One stable page of measurements and an optional cursor for the next page."""
    items: tuple[Measurement, ...]
    next_cursor: MeasurementCursor | None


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
            apply_migrations(connection)

    def save(self, measurement: Measurement) -> int:
        with self._connection() as connection:
            cursor = connection.execute(
                """INSERT INTO measurements
                (sensor_id, metric, value, unit, observed_at, quality, calibration_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (measurement.sensor_id, measurement.metric, measurement.value,
                 measurement.unit, measurement.observed_at, measurement.quality.value,
                 measurement.calibration_id),
            )
            return int(cursor.lastrowid)

    def latest(self, sensor_id: str, metric: str) -> Measurement | None:
        with self._connection() as connection:
            row = connection.execute(
                """SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id
                FROM measurements WHERE sensor_id = ? AND metric = ?
                ORDER BY observed_at DESC, id DESC LIMIT 1""",
                (sensor_id, metric),
            ).fetchone()
        return self._to_measurement(row) if row is not None else None

    def list_measurements(
        self, sensor_id: str | None = None, limit: int = 100, *,
        metric: str | None = None, start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Measurement]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        for name, bound in (("start", start), ("end", end)):
            if bound is not None and (bound.tzinfo is None or bound.utcoffset() is None):
                raise ValueError(f"{name} must include a timezone")
        if start is not None and end is not None and start > end:
            raise ValueError("start cannot be later than end")
        query = ("SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id, id "
                 "FROM measurements")
        clauses: list[str] = []
        parameters: list[object] = []
        if sensor_id is not None:
            clauses.append("sensor_id = ?"); parameters.append(sensor_id)
        if metric is not None:
            clauses.append("metric = ?"); parameters.append(metric)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        if start is None and end is None:
            query += " ORDER BY observed_at DESC, id DESC LIMIT ?"; parameters.append(limit)
            with self._connection() as connection:
                rows = connection.execute(query, tuple(parameters)).fetchall()
            return [self._to_measurement(row) for row in rows]
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        filtered = []
        for row in rows:
            instant = self._parse_timestamp(row["observed_at"])
            if start is not None and instant < start: continue
            if end is not None and instant > end: continue
            filtered.append((instant.astimezone(timezone.utc), int(row["id"]), self._to_measurement(row)))
        filtered.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in filtered[:limit]]

    def page_measurements(
        self, *, limit: int = 100, cursor: MeasurementCursor | None = None,
        sensor_id: str | None = None, metric: str | None = None,
    ) -> MeasurementPage:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        if cursor is not None:
            if not isinstance(cursor, MeasurementCursor):
                raise TypeError("cursor must be a MeasurementCursor")
            if isinstance(cursor.row_id, bool) or not isinstance(cursor.row_id, int) or cursor.row_id < 1:
                raise ValueError("cursor row_id must be a positive integer")
            self._parse_timestamp(cursor.observed_at)
        query = ("SELECT sensor_id, metric, value, unit, observed_at, quality, calibration_id, id "
                 "FROM measurements")
        clauses: list[str] = []
        parameters: list[object] = []
        if sensor_id is not None: clauses.append("sensor_id = ?"); parameters.append(sensor_id)
        if metric is not None: clauses.append("metric = ?"); parameters.append(metric)
        if cursor is not None:
            clauses.append("(observed_at < ? OR (observed_at = ? AND id < ?))")
            parameters.extend((cursor.observed_at, cursor.observed_at, cursor.row_id))
        if clauses: query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY observed_at DESC, id DESC LIMIT ?"; parameters.append(limit + 1)
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        has_more = len(rows) > limit
        selected = rows[:limit]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = MeasurementCursor(last["observed_at"], int(last["id"]))
        return MeasurementPage(tuple(self._to_measurement(row) for row in selected), next_cursor)

    def iter_measurements(
        self, *, page_size: int = 500, sensor_id: str | None = None,
        metric: str | None = None,
    ) -> Iterator[Measurement]:
        """Stream newest-first history using bounded keyset pages.

        The iterator holds no database connection between pages. Concurrent
        inserts may appear only if they sort after the current cursor.
        """
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 1000:
            raise ValueError("page_size must be between 1 and 1000")
        cursor: MeasurementCursor | None = None
        while True:
            page = self.page_measurements(
                limit=page_size, cursor=cursor, sensor_id=sensor_id, metric=metric
            )
            yield from page.items
            if page.next_cursor is None:
                break
            cursor = page.next_cursor

    @staticmethod
    def _parse_timestamp(value: str) -> datetime:
        try: instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("stored observed_at must be valid ISO 8601") from exc
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("stored observed_at must include a timezone")
        return instant

    @staticmethod
    def _to_measurement(row: sqlite3.Row) -> Measurement:
        return Measurement(row["sensor_id"], row["metric"], row["value"], row["unit"],
                           row["observed_at"], Quality(row["quality"]), row["calibration_id"])

    def count_before(
        self, cutoff: datetime, *, sensor_id: str | None = None,
        quality: Quality | None = None,
    ) -> int:
        """Count old readings, optionally scoped to one sensor and quality state."""
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("cutoff must include a timezone")
        if quality is not None and not isinstance(quality, Quality):
            raise ValueError("quality must be a Quality value")
        query = "SELECT observed_at FROM measurements"
        clauses: list[str] = []
        parameters: list[object] = []
        if sensor_id is not None:
            clauses.append("sensor_id = ?"); parameters.append(sensor_id)
        if quality is not None:
            clauses.append("quality = ?"); parameters.append(quality.value)
        if clauses: query += " WHERE " + " AND ".join(clauses)
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        return sum(self._parse_timestamp(row["observed_at"]) < cutoff for row in rows)

    def quality_counts(
        self, *, sensor_id: str | None = None, metric: str | None = None,
        start: datetime | None = None, end: datetime | None = None,
    ) -> dict[str, int]:
        for name, bound in (("start", start), ("end", end)):
            if bound is not None and (bound.tzinfo is None or bound.utcoffset() is None):
                raise ValueError(f"{name} must include a timezone")
        if start is not None and end is not None and start > end:
            raise ValueError("start cannot be later than end")
        query = "SELECT quality, observed_at FROM measurements"
        clauses: list[str] = []; parameters: list[object] = []
        if sensor_id is not None: clauses.append("sensor_id = ?"); parameters.append(sensor_id)
        if metric is not None: clauses.append("metric = ?"); parameters.append(metric)
        if clauses: query += " WHERE " + " AND ".join(clauses)
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        counts: dict[str, int] = {}
        for row in rows:
            if start is not None or end is not None:
                instant = self._parse_timestamp(row["observed_at"])
                if start is not None and instant < start: continue
                if end is not None and instant > end: continue
            key = str(row["quality"]); counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    def prune_before(
        self, cutoff: datetime, *, sensor_id: str | None = None,
        quality: Quality | None = None,
    ) -> int:
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("cutoff must include a timezone")
        if quality is not None and not isinstance(quality, Quality):
            raise ValueError("quality must be a Quality value")
        query = "SELECT id, observed_at FROM measurements"
        clauses: list[str] = []; parameters: list[object] = []
        if sensor_id is not None: clauses.append("sensor_id = ?"); parameters.append(sensor_id)
        if quality is not None: clauses.append("quality = ?"); parameters.append(quality.value)
        if clauses: query += " WHERE " + " AND ".join(clauses)
        with self._connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
            expired_ids = [int(row["id"]) for row in rows
                           if self._parse_timestamp(row["observed_at"]) < cutoff]
            deleted = 0
            for offset in range(0, len(expired_ids), 500):
                batch = expired_ids[offset:offset + 500]
                placeholders = ",".join("?" for _ in batch)
                deleted += int(connection.execute(
                    f"DELETE FROM measurements WHERE id IN ({placeholders})", tuple(batch)
                ).rowcount)
            return deleted
