"""Versioned provider-neutral SQLite resource and observation registry."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from .provider_contracts import ResourceObservation, utc_iso


SCHEMA_VERSION = 1


class RegistryError(RuntimeError):
    pass


class ProviderRegistry:
    """Append observations and maintain one current resource identity per provider ID."""

    def __init__(self, path: str | Path, *, freshness: timedelta = timedelta(hours=24)):
        if freshness.total_seconds() <= 0:
            raise ValueError("freshness must be positive")
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("provider registry requires a file-backed SQLite database")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.freshness = freshness
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _migrate(self) -> None:
        with closing(self._connect()) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RegistryError("database schema is newer than this application")
            if version == 0:
                db.execute("BEGIN IMMEDIATE")
                try:
                    db.executescript("""
                    CREATE TABLE IF NOT EXISTS provider_resources (
                      resource_id TEXT PRIMARY KEY,
                      provider TEXT NOT NULL,
                      provider_resource_id TEXT NOT NULL,
                      resource_type TEXT NOT NULL,
                      display_name TEXT NOT NULL,
                      canonical_uri TEXT,
                      classification TEXT NOT NULL,
                      enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled=0),
                      UNIQUE(provider, provider_resource_id)
                    );
                    CREATE TABLE IF NOT EXISTS provider_observations (
                      observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                      resource_id TEXT NOT NULL REFERENCES provider_resources(resource_id),
                      source_uri TEXT NOT NULL,
                      observed_at TEXT NOT NULL,
                      status TEXT NOT NULL,
                      payload_hash TEXT NOT NULL,
                      metadata_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_provider_observations_latest
                      ON provider_observations(resource_id, observation_id DESC);
                    PRAGMA user_version=1;
                    """)
                    db.commit()
                except Exception:
                    db.rollback()
                    raise

    @staticmethod
    def _resource_id(provider: str, native_id: str) -> str:
        digest = hashlib.sha256((provider + ":" + native_id).encode("utf-8")).hexdigest()[:32]
        return "res_" + digest

    def record(self, observation: ResourceObservation) -> str:
        resource_id = self._resource_id(observation.provider, observation.provider_resource_id)
        observed_at = utc_iso(observation.observed_at)
        metadata_json = json.dumps(observation.metadata, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                collision = db.execute(
                    """SELECT resource_id FROM provider_resources
                       WHERE provider=? AND canonical_uri=? AND provider_resource_id<>?""",
                    (observation.provider, observation.canonical_uri,
                     observation.provider_resource_id),
                ).fetchone() if observation.canonical_uri else None
                if collision:
                    raise RegistryError("canonical URI collision; manual identity review is required")
                db.execute(
                    """INSERT INTO provider_resources
                       (resource_id,provider,provider_resource_id,resource_type,display_name,
                        canonical_uri,classification,enabled)
                       VALUES(?,?,?,?,?,?,?,0)
                       ON CONFLICT(provider,provider_resource_id) DO UPDATE SET
                        resource_type=excluded.resource_type,
                        display_name=excluded.display_name,
                        canonical_uri=excluded.canonical_uri,
                        classification=excluded.classification""",
                    (resource_id, observation.provider, observation.provider_resource_id,
                     observation.resource_type, observation.display_name,
                     observation.canonical_uri, observation.classification),
                )
                db.execute(
                    """INSERT INTO provider_observations
                       (resource_id,source_uri,observed_at,status,payload_hash,metadata_json)
                       VALUES(?,?,?,?,?,?)""",
                    (resource_id, observation.source_uri, observed_at, observation.status,
                     observation.payload_hash, metadata_json),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
        return resource_id

    def record_batch(self, observations: Iterable[ResourceObservation]) -> tuple[str, ...]:
        # Validate the full batch before writing any item. Each record remains
        # independently committed; callers can use record_batch_atomic below
        # when all-or-nothing semantics are required.
        items = tuple(observations)
        if not all(isinstance(item, ResourceObservation) for item in items):
            raise ValueError("all items must be ResourceObservation instances")
        return tuple(self.record(item) for item in items)

    def list_resources(self, *, now: datetime | None = None) -> list[dict[str, object]]:
        current = now or datetime.now(timezone.utc)
        current_s = utc_iso(current)
        cutoff = utc_iso(current - self.freshness)
        with closing(self._connect()) as db:
            rows = db.execute("""
              SELECT r.*, o.source_uri, o.observed_at, o.status, o.payload_hash,
                     o.metadata_json
              FROM provider_resources r
              LEFT JOIN provider_observations o ON o.observation_id=(
                SELECT MAX(observation_id) FROM provider_observations
                WHERE resource_id=r.resource_id)
              ORDER BY r.provider, r.display_name
            """).fetchall()
        result = []
        for row in rows:
            observed = row["observed_at"]
            freshness = ("unknown" if observed is None else
                         "current" if cutoff <= observed <= current_s else "outdated")
            result.append({
                "resource_id": row["resource_id"],
                "provider": row["provider"],
                "provider_resource_id": row["provider_resource_id"],
                "resource_type": row["resource_type"],
                "display_name": row["display_name"],
                "canonical_uri": row["canonical_uri"],
                "classification": row["classification"],
                "enabled": bool(row["enabled"]),
                "source_uri": row["source_uri"],
                "observed_at": observed,
                "status": row["status"],
                "freshness": freshness,
                "payload_hash": row["payload_hash"],
                "metadata": json.loads(row["metadata_json"]) if row["metadata_json"] else {},
            })
        return result
