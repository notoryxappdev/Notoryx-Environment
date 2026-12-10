"""SQLite persistence for immutable sensor calibration profiles."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .calibration import Calibration


class CalibrationStore:
    """Persist calibration definitions independently of sensor hardware."""

    def __init__(self, database: str | Path) -> None:
        raw = str(database)
        if raw == ":memory:":
            raise ValueError("use a file-backed database for persistent calibrations")
        self.database = str(Path(raw).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS calibrations (
                    calibration_id TEXT PRIMARY KEY,
                    schema_version INTEGER NOT NULL,
                    document TEXT NOT NULL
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

    @staticmethod
    def _serialize(calibration: Calibration) -> str:
        return json.dumps(
            {
                "calibration_id": calibration.calibration_id,
                "sensor_id": calibration.sensor_id,
                "metric": calibration.metric,
                "unit": calibration.unit,
                "scale": calibration.scale,
                "offset": calibration.offset,
                "valid_from": calibration.valid_from.isoformat() if calibration.valid_from else None,
                "valid_until": calibration.valid_until.isoformat() if calibration.valid_until else None,
            },
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @staticmethod
    def _deserialize(document: str) -> Calibration:
        try:
            payload = json.loads(document)
            if not isinstance(payload, dict) or set(payload) != {
                "calibration_id", "sensor_id", "metric", "unit", "scale",
                "offset", "valid_from", "valid_until",
            }:
                raise ValueError("calibration document has missing or unknown fields")
            for field in ("valid_from", "valid_until"):
                if payload[field] is not None:
                    payload[field] = datetime.fromisoformat(payload[field])
            return Calibration(**payload)
        except (TypeError, KeyError, json.JSONDecodeError) as exc:
            raise ValueError("stored calibration document is invalid") from exc

    def save(self, calibration: Calibration) -> None:
        """Insert or replace one immutable calibration by its stable ID."""
        if not isinstance(calibration, Calibration):
            raise TypeError("calibration must be a Calibration")
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO calibrations (calibration_id, schema_version, document)
                VALUES (?, 1, ?)
                ON CONFLICT(calibration_id) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    document = excluded.document""",
                (calibration.calibration_id, self._serialize(calibration)),
            )

    def get(self, calibration_id: str) -> Calibration | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT schema_version, document FROM calibrations WHERE calibration_id = ?",
                (calibration_id,),
            ).fetchone()
        if row is None:
            return None
        if row["schema_version"] != 1:
            raise ValueError(f"unsupported calibration schema version: {row['schema_version']}")
        calibration = self._deserialize(row["document"])
        if calibration.calibration_id != calibration_id:
            raise ValueError("stored calibration ID does not match its database key")
        return calibration

    def list_ids(self, *, sensor_id: str | None = None) -> tuple[str, ...]:
        query = "SELECT calibration_id FROM calibrations"
        parameters: tuple[object, ...] = ()
        if sensor_id is not None:
            query += " WHERE json_extract(document, '$.sensor_id') = ?"
            parameters = (sensor_id,)
        query += " ORDER BY calibration_id"
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(row["calibration_id"] for row in rows)

    def delete(self, calibration_id: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM calibrations WHERE calibration_id = ?", (calibration_id,)
            )
            return cursor.rowcount == 1


    def select_active(
        self, sensor_id: str, metric: str, unit: str, *, at: datetime
    ) -> Calibration | None:
        """Select the sole calibration valid for a sensor/metric/unit at an instant.

        Returns None when no profile matches. Overlapping active profiles are
        rejected rather than silently choosing one, since that would make
        calibrated measurements depend on incidental storage ordering.
        """
        for name, value in (("sensor_id", sensor_id), ("metric", metric), ("unit", unit)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("at must include a timezone")
        matches: list[Calibration] = []
        for calibration_id in self.list_ids(sensor_id=sensor_id):
            calibration = self.get(calibration_id)
            if (
                calibration is not None
                and calibration.metric == metric
                and calibration.unit == unit
                and calibration.is_valid_at(at)
            ):
                matches.append(calibration)
        if len(matches) > 1:
            ids = ", ".join(sorted(item.calibration_id for item in matches))
            raise ValueError(f"multiple active calibrations match: {ids}")
        return matches[0] if matches else None
