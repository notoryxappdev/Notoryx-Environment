"""SQLite-backed history for generated threshold alerts."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .alerts import Alert


@dataclass(frozen=True)
class AlertEvent:
    id: int
    alert: Alert
    created_at: str


class AlertHistory:
    """Persist alert events separately from raw sensor measurements."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(Path(database).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS alert_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sensor_id TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    value REAL NOT NULL,
                    unit TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_events_created "
                "ON alert_events(created_at DESC, id DESC)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def record(self, alert: Alert, *, created_at: datetime | None = None) -> int:
        """Record an alert at an aware instant and return its event ID."""
        instant = created_at or datetime.now(timezone.utc)
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("created_at must include a timezone")
        timestamp = instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO alert_events
                (sensor_id, metric, value, unit, severity, created_at)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (alert.sensor_id, alert.metric, alert.value, alert.unit,
                 alert.severity, timestamp),
            )
            return int(cursor.lastrowid)

    def list_events(self, *, limit: int = 100) -> list[AlertEvent]:
        """Return newest alert events first, with a bounded result size."""
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT id, sensor_id, metric, value, unit, severity, created_at
                FROM alert_events ORDER BY created_at DESC, id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            AlertEvent(
                id=int(row["id"]),
                alert=Alert(row["sensor_id"], row["metric"], row["value"],
                            row["unit"], row["severity"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]
