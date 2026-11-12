"""SQLite resource registry with immutable observation history."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


def _time(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("observation times must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


class ResourceRegistry:
    def __init__(self, path: str | Path, *, freshness: timedelta = timedelta(hours=24)):
        if freshness.total_seconds() <= 0:
            raise ValueError("freshness must be positive")
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("resource registry requires a file-backed SQLite database")
        self.freshness = freshness
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        if self.path != ":memory:":
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        return db

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS resources (
              resource_id TEXT PRIMARY KEY, provider TEXT NOT NULL,
              provider_id TEXT NOT NULL, full_name TEXT NOT NULL,
              canonical_url TEXT, visibility TEXT NOT NULL,
              classification TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
              UNIQUE(provider, provider_id)
            );
            CREATE TABLE IF NOT EXISTS observations (
              observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
              resource_id TEXT NOT NULL REFERENCES resources(resource_id),
              source_url TEXT NOT NULL, observed_at TEXT NOT NULL,
              default_branch TEXT, archived INTEGER NOT NULL,
              description TEXT, source_revision TEXT,
              payload_hash TEXT NOT NULL, status TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_observations_resource
              ON observations(resource_id, observation_id DESC);
            """)

    @staticmethod
    def _resource_id(provider: str, provider_id: str) -> str:
        return "res_" + hashlib.sha256((provider + ":" + provider_id).encode()).hexdigest()[:32]

    def record(self, repository: dict[str, Any], *, observed_at: datetime | None = None) -> str:
        if repository.get("provider") != "github":
            raise ValueError("unsupported provider")
        provider_id = str(repository.get("provider_id", ""))
        full_name = repository.get("full_name")
        visibility = repository.get("visibility")
        url = repository.get("html_url")
        if not provider_id.isdigit() or not full_name or visibility not in {"public", "private"}:
            raise ValueError("invalid repository observation")
        if not isinstance(url, str) or url.rstrip("/") != "https://github.com/" + full_name:
            raise ValueError("canonical GitHub URL does not match repository identity")
        resource_id = self._resource_id("github", provider_id)
        when = _time(observed_at or datetime.now(UTC))
        classification = "confidential" if visibility == "private" else "public"
        payload = json.dumps(repository, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        payload_hash = hashlib.sha256(payload.encode()).hexdigest()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            duplicate = db.execute(
                """SELECT resource_id FROM resources
                WHERE provider='github' AND canonical_url=? AND provider_id<>?""",
                (url, provider_id),
            ).fetchone()
            if duplicate:
                db.rollback()
                raise ValueError("canonical URL collision; identity requires manual review")
            db.execute(
                """INSERT INTO resources
              (resource_id,provider,provider_id,full_name,canonical_url,visibility,classification,enabled)
              VALUES(?,?,?,?,?,?,?,0)
              ON CONFLICT(provider,provider_id) DO UPDATE SET
              full_name=excluded.full_name,canonical_url=excluded.canonical_url,
              visibility=excluded.visibility,classification=excluded.classification""",
                (resource_id, "github", provider_id, full_name, url, visibility, classification),
            )
            db.execute(
                """INSERT INTO observations
              (resource_id,source_url,observed_at,default_branch,archived,description,
               source_revision,payload_hash,status) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    resource_id,
                    url,
                    when,
                    repository.get("default_branch"),
                    int(bool(repository.get("archived"))),
                    repository.get("description"),
                    None,
                    payload_hash,
                    "observed",
                ),
            )
            db.commit()
        return resource_id

    def list_resources(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        current = now or datetime.now(UTC)
        current_s = _time(current)
        cutoff = _time(current - self.freshness)
        with closing(self._connect()) as db:
            rows = db.execute("""
              SELECT r.*, o.observed_at, o.default_branch, o.archived,
                     o.description, o.payload_hash
              FROM resources r LEFT JOIN observations o ON o.observation_id=(
                SELECT MAX(observation_id) FROM observations WHERE resource_id=r.resource_id)
              ORDER BY r.full_name
            """).fetchall()
        result = []
        for row in rows:
            observed = row["observed_at"]
            freshness = (
                "unknown"
                if observed is None
                else ("current" if observed >= cutoff and observed <= current_s else "outdated")
            )
            result.append(
                {
                    "resource_id": row["resource_id"],
                    "provider": row["provider"],
                    "provider_id": row["provider_id"],
                    "full_name": row["full_name"],
                    "url": row["canonical_url"],
                    "visibility": row["visibility"],
                    "classification": row["classification"],
                    "enabled": bool(row["enabled"]),
                    "observed_at": observed,
                    "freshness": freshness,
                    "default_branch": row["default_branch"],
                    "archived": bool(row["archived"]),
                    "description": row["description"],
                    "payload_hash": row["payload_hash"],
                }
            )
        return result
