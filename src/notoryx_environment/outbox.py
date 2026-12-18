"""Durable local outbox for alert payloads awaiting transport delivery."""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator


class AlertOutbox:
    """Persist outbound payloads independently of any mesh transport."""

    def __init__(self, database: str | Path) -> None:
        raw = str(database)
        if raw == ":memory:":
            raise ValueError("use a file-backed database for durable outbox storage")
        self.database = str(Path(raw).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS alert_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedupe_key TEXT NOT NULL UNIQUE,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    next_attempt_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    delivered_at TEXT,
                    claim_token TEXT,
                    lease_until TEXT
                )"""
            )
            columns = {row["name"] for row in connection.execute(
                "PRAGMA table_info(alert_outbox)"
            )}
            if "claim_token" not in columns:
                connection.execute("ALTER TABLE alert_outbox ADD COLUMN claim_token TEXT")
            if "lease_until" not in columns:
                connection.execute("ALTER TABLE alert_outbox ADD COLUMN lease_until TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_outbox_due "
                "ON alert_outbox(delivered_at, next_attempt_at, lease_until, id)"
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
    def _timestamp(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value.astimezone(timezone.utc).isoformat()

    def enqueue(self, dedupe_key: str, payload: str, *, now: datetime | None = None) -> int:
        """Insert one payload idempotently and return its row ID."""
        if not isinstance(dedupe_key, str) or not dedupe_key.strip() or not payload:
            raise ValueError("dedupe_key and payload must be non-empty")
        created = self._timestamp(now or datetime.now(timezone.utc))
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO alert_outbox
                (dedupe_key, payload, created_at, next_attempt_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(dedupe_key) DO NOTHING""",
                (dedupe_key, payload, created, created),
            )
            row = connection.execute(
                "SELECT id FROM alert_outbox WHERE dedupe_key = ?", (dedupe_key,)
            ).fetchone()
            return int(row["id"])

    @staticmethod
    def _validate_max_attempts(max_attempts: int | None) -> None:
        if max_attempts is not None and (
            isinstance(max_attempts, bool) or not isinstance(max_attempts, int)
            or max_attempts < 1
        ):
            raise ValueError("max_attempts must be a positive integer")

    def due(
        self, *, now: datetime | None = None, limit: int = 100,
        max_attempts: int | None = None,
    ) -> list[dict[str, object]]:
        """Return due rows not leased and below an optional retry ceiling."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        self._validate_max_attempts(max_attempts)
        instant = self._timestamp(now or datetime.now(timezone.utc))
        query = """SELECT id, dedupe_key, payload, attempts, next_attempt_at
                   FROM alert_outbox
                   WHERE delivered_at IS NULL AND next_attempt_at <= ?
                     AND (lease_until IS NULL OR lease_until <= ?)"""
        parameters: tuple[object, ...] = (instant, instant)
        if max_attempts is not None:
            query += " AND attempts < ?"
            parameters += (max_attempts,)
        query += " ORDER BY next_attempt_at, id LIMIT ?"
        parameters += (limit,)
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    def claim_due(
        self, *, now: datetime | None = None, lease_seconds: int = 60,
        limit: int = 100, max_attempts: int | None = None,
    ) -> list[dict[str, object]]:
        """Atomically claim due rows below an optional retry ceiling."""
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or lease_seconds < 1:
            raise ValueError("lease_seconds must be a positive integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        self._validate_max_attempts(max_attempts)
        instant = now or datetime.now(timezone.utc)
        instant_text = self._timestamp(instant)
        lease_text = self._timestamp(instant + timedelta(seconds=lease_seconds))
        query = """SELECT id, dedupe_key, payload, attempts, next_attempt_at
                   FROM alert_outbox
                   WHERE delivered_at IS NULL AND next_attempt_at <= ?
                     AND (lease_until IS NULL OR lease_until <= ?)"""
        parameters: tuple[object, ...] = (instant_text, instant_text)
        if max_attempts is not None:
            query += " AND attempts < ?"
            parameters += (max_attempts,)
        query += " ORDER BY next_attempt_at, id LIMIT ?"
        parameters += (limit,)
        claimed: list[dict[str, object]] = []
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(query, parameters).fetchall()
            for row in rows:
                token = uuid.uuid4().hex
                connection.execute(
                    "UPDATE alert_outbox SET claim_token = ?, lease_until = ? WHERE id = ?",
                    (token, lease_text, row["id"]),
                )
                item = dict(row)
                item.update(claim_token=token, lease_until=lease_text)
                claimed.append(item)
        return claimed

    def renew_lease(
        self, item_id: int, claim_token: str, *,
        now: datetime | None = None, lease_seconds: int = 60,
    ) -> bool:
        """Extend a live claim; expired or superseded claim tokens cannot renew."""
        if not isinstance(claim_token, str) or not claim_token.strip():
            raise ValueError("claim_token must be non-empty")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or lease_seconds < 1:
            raise ValueError("lease_seconds must be a positive integer")
        instant = now or datetime.now(timezone.utc)
        instant_text = self._timestamp(instant)
        lease_text = self._timestamp(instant + timedelta(seconds=lease_seconds))
        with self._connection() as connection:
            cursor = connection.execute(
                """UPDATE alert_outbox SET lease_until = ?
                WHERE id = ? AND claim_token = ? AND delivered_at IS NULL
                  AND lease_until > ?""",
                (lease_text, item_id, claim_token, instant_text),
            )
            return cursor.rowcount == 1

    def release_claim(
        self, item_id: int, claim_token: str, *, now: datetime | None = None
    ) -> bool:
        """Release a worker claim without recording a failed delivery attempt.

        The item becomes eligible for another worker immediately. A stale token
        cannot release a claim that has expired or been reassigned.
        """
        if not isinstance(claim_token, str) or not claim_token.strip():
            raise ValueError("claim_token must be non-empty")
        instant = self._timestamp(now or datetime.now(timezone.utc))
        with self._connection() as connection:
            cursor = connection.execute(
                """UPDATE alert_outbox
                SET claim_token = NULL, lease_until = NULL
                WHERE id = ? AND claim_token = ? AND delivered_at IS NULL
                  AND lease_until > ?""",
                (item_id, claim_token, instant),
            )
            return cursor.rowcount == 1

    def acknowledge(
        self, item_id: int, *, delivered_at: datetime | None = None,
        claim_token: str | None = None,
    ) -> bool:
        """Mark delivery complete; supply a claim token to enforce ownership."""
        timestamp = self._timestamp(delivered_at or datetime.now(timezone.utc))
        sql = (
            "UPDATE alert_outbox SET delivered_at = ?, last_error = NULL, "
            "claim_token = NULL, lease_until = NULL WHERE id = ? AND delivered_at IS NULL"
        )
        parameters: tuple[object, ...] = (timestamp, item_id)
        if claim_token is not None:
            sql += " AND claim_token = ?"
            parameters += (claim_token,)
        with self._connection() as connection:
            return connection.execute(sql, parameters).rowcount == 1

    def acknowledge_key_prefix(
        self, prefix: str, *, delivered_at: datetime | None = None
    ) -> list[int]:
        """Mark undelivered rows whose dedupe key starts with ``prefix`` delivered.

        Any claim on those rows is cleared. Returns the IDs that changed.
        """
        if not isinstance(prefix, str) or not prefix.strip():
            raise ValueError("prefix must be non-empty")
        timestamp = self._timestamp(delivered_at or datetime.now(timezone.utc))
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT id FROM alert_outbox
                WHERE dedupe_key >= ? AND dedupe_key < ? AND delivered_at IS NULL
                ORDER BY id""",
                (prefix, prefix + "\U0010ffff"),
            ).fetchall()
            ids = [int(row["id"]) for row in rows]
            for item_id in ids:
                connection.execute(
                    "UPDATE alert_outbox SET delivered_at = ?, last_error = NULL, "
                    "claim_token = NULL, lease_until = NULL WHERE id = ?",
                    (timestamp, item_id),
                )
        return ids

    def reschedule(
        self, item_id: int, *, retry_at: datetime, error: str,
        claim_token: str | None = None,
    ) -> bool:
        """Record a failed attempt and release the claim for a later retry."""
        timestamp = self._timestamp(retry_at)
        if not isinstance(error, str) or not error.strip():
            raise ValueError("error must be non-empty")
        sql = (
            "UPDATE alert_outbox SET attempts = attempts + 1, next_attempt_at = ?, "
            "last_error = ?, claim_token = NULL, lease_until = NULL "
            "WHERE id = ? AND delivered_at IS NULL"
        )
        parameters: tuple[object, ...] = (timestamp, error, item_id)
        if claim_token is not None:
            sql += " AND claim_token = ?"
            parameters += (claim_token,)
        with self._connection() as connection:
            return connection.execute(sql, parameters).rowcount == 1

    def stats(self, *, now: datetime | None = None) -> dict[str, object]:
        """Return queue counts and the oldest pending creation timestamp."""
        instant = self._timestamp(now or datetime.now(timezone.utc))
        with self._connection() as connection:
            row = connection.execute(
                """SELECT
                    count(*) AS total,
                    sum(CASE WHEN delivered_at IS NULL THEN 1 ELSE 0 END) AS pending,
                    sum(CASE WHEN delivered_at IS NOT NULL THEN 1 ELSE 0 END) AS delivered,
                    sum(CASE WHEN delivered_at IS NULL AND next_attempt_at <= ?
                              AND (lease_until IS NULL OR lease_until <= ?) THEN 1 ELSE 0 END) AS due,
                    sum(CASE WHEN delivered_at IS NULL AND lease_until > ? THEN 1 ELSE 0 END) AS leased,
                    min(CASE WHEN delivered_at IS NULL THEN created_at END) AS oldest_pending_at
                FROM alert_outbox""",
                (instant, instant, instant),
            ).fetchone()
        return {
            "total": int(row["total"] or 0), "pending": int(row["pending"] or 0),
            "delivered": int(row["delivered"] or 0), "due": int(row["due"] or 0),
            "leased": int(row["leased"] or 0), "oldest_pending_at": row["oldest_pending_at"],
        }

    def purge_delivered(self, *, before: datetime, limit: int = 1000) -> int:
        """Delete only delivered rows older than the aware cutoff, in bounded batches."""
        cutoff = self._timestamp(before)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT id FROM alert_outbox
                WHERE delivered_at IS NOT NULL AND delivered_at < ?
                ORDER BY delivered_at, id LIMIT ?""",
                (cutoff, limit),
            ).fetchall()
            ids = [int(row["id"]) for row in rows]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            cursor = connection.execute(
                f"DELETE FROM alert_outbox WHERE id IN ({placeholders})", tuple(ids)
            )
            return int(cursor.rowcount)

    @staticmethod
    def _validate_max_attempts(max_attempts: int | None) -> None:
        if max_attempts is not None and (
            isinstance(max_attempts, bool) or not isinstance(max_attempts, int)
            or max_attempts < 1
        ):
            raise ValueError("max_attempts must be a positive integer")

    def exhausted(
        self, max_attempts: int, *, limit: int = 100
    ) -> list[dict[str, object]]:
        """List undelivered rows that reached a caller-defined retry ceiling."""
        self._validate_max_attempts(max_attempts)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT id, dedupe_key, payload, attempts, last_error, next_attempt_at
                FROM alert_outbox
                WHERE delivered_at IS NULL AND attempts >= ?
                ORDER BY attempts DESC, id LIMIT ?""",
                (max_attempts, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def pending_count(self) -> int:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT count(*) FROM alert_outbox WHERE delivered_at IS NULL"
            ).fetchone()
        return int(row[0])


    def health_snapshot(
        self, *, now: datetime | None = None, max_attempts: int | None = None
    ) -> dict[str, object]:
        """Return queue health counters and the next unleased retry time.

        max_attempts is optional because retry ceilings are a worker policy,
        not an intrinsic property of an outbox row. When supplied, exhausted
        counts undelivered rows at or above that ceiling.
        """
        self._validate_max_attempts(max_attempts)
        instant = self._timestamp(now or datetime.now(timezone.utc))
        snapshot = self.stats(now=now)
        with self._connection() as connection:
            row = connection.execute(
                """SELECT
                    sum(CASE WHEN delivered_at IS NULL AND last_error IS NOT NULL
                             THEN 1 ELSE 0 END) AS failed,
                    sum(CASE WHEN delivered_at IS NULL AND attempts > 0
                                  AND next_attempt_at > ?
                                  AND (lease_until IS NULL OR lease_until <= ?)
                             THEN 1 ELSE 0 END) AS retry_waiting,
                    sum(CASE WHEN delivered_at IS NULL AND attempts >= ?
                             THEN 1 ELSE 0 END) AS exhausted,
                    min(CASE WHEN delivered_at IS NULL AND next_attempt_at > ?
                                  AND (lease_until IS NULL OR lease_until <= ?)
                             THEN next_attempt_at END) AS next_retry_at
                FROM alert_outbox""",
                (instant, instant, max_attempts, instant, instant),
            ).fetchone()
        snapshot.update({
            "failed": int(row["failed"] or 0),
            "retry_waiting": int(row["retry_waiting"] or 0),
            "exhausted": int(row["exhausted"] or 0),
            "next_retry_at": row["next_retry_at"],
        })
        return snapshot
