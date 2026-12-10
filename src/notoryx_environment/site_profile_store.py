"""SQLite persistence for versioned environmental site profiles."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .site_profiles import PROFILE_SCHEMA_VERSION, SiteProfile


class SiteProfileStore:
    """Persist named site profiles locally with atomic replacement semantics."""

    def __init__(self, database: str | Path) -> None:
        raw = str(database)
        if raw == ":memory:":
            raise ValueError("use a file-backed database for persistent site profiles")
        self.database = str(Path(raw).expanduser())
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS site_profiles (
                    site_id TEXT PRIMARY KEY,
                    schema_version INTEGER NOT NULL,
                    document TEXT NOT NULL,
                    updated_at TEXT NOT NULL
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
    def _timestamp(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must include a timezone")
        return value.astimezone(timezone.utc).isoformat()

    def save(self, profile: SiteProfile, *, updated_at: datetime | None = None) -> None:
        """Insert or atomically replace a profile with the same site ID."""
        if not isinstance(profile, SiteProfile):
            raise TypeError("profile must be a SiteProfile")
        timestamp = self._timestamp(updated_at or datetime.now(timezone.utc))
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO site_profiles (site_id, schema_version, document, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(site_id) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    document = excluded.document,
                    updated_at = excluded.updated_at""",
                (profile.site_id, PROFILE_SCHEMA_VERSION, profile.to_json(), timestamp),
            )

    def get(self, site_id: str) -> SiteProfile | None:
        """Load and validate a profile by site ID."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT schema_version, document FROM site_profiles WHERE site_id = ?",
                (site_id,),
            ).fetchone()
        if row is None:
            return None
        if int(row["schema_version"]) != PROFILE_SCHEMA_VERSION:
            raise ValueError(
                f"unsupported stored profile schema version: {row['schema_version']}"
            )
        profile = SiteProfile.from_json(row["document"])
        if profile.site_id != site_id:
            raise ValueError("stored profile site_id does not match its database key")
        return profile

    def delete(self, site_id: str) -> bool:
        """Delete a profile and report whether a row existed."""
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM site_profiles WHERE site_id = ?", (site_id,)
            )
            return cursor.rowcount == 1

    def site_ids(self) -> tuple[str, ...]:
        """Return all stored site IDs in deterministic order."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT site_id FROM site_profiles ORDER BY site_id"
            ).fetchall()
        return tuple(row["site_id"] for row in rows)
