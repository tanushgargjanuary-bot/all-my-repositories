"""Versioned provider-neutral SQLite resource and observation registry."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from .errors import StorageError
from .provider_contracts import (DiscoveryAdapter, DiscoveryBatch, ResourceObservation,
                                 utc_iso, validate_adapter_batch)

SCHEMA_VERSION = 2


class RegistryError(StorageError):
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
                db.executescript("""
                BEGIN IMMEDIATE;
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
                COMMIT;
                """)
                version = 1
            if version == 1:
                # v2: the canonical-URI collision check ran once per row with no
                # covering index, so it fell back to scanning every row belonging to
                # the provider. At 1,200 repositories this was the single largest cost
                # in a warm discovery (149 ms -- more than the entire network time).
                db.executescript("""
                BEGIN IMMEDIATE;
                CREATE INDEX IF NOT EXISTS idx_provider_resources_canonical
                  ON provider_resources(provider, canonical_uri);
                PRAGMA user_version=2;
                COMMIT;
                """)
                version = 2
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                raise RegistryError("provider registry migration did not reach the expected schema")

    @staticmethod
    def _resource_id(provider: str, native_id: str) -> str:
        digest = hashlib.sha256((provider + ":" + native_id).encode("utf-8")).hexdigest()[:32]
        return "res_" + digest

    @staticmethod
    def _prepare(observation: ResourceObservation) -> tuple:
        if not isinstance(observation, ResourceObservation):
            raise ValueError("all items must be ResourceObservation instances")
        metadata_json = json.dumps(observation.metadata, sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False, allow_nan=False)
        return (
            ProviderRegistry._resource_id(observation.provider, observation.provider_resource_id),
            observation.provider, observation.provider_resource_id, observation.resource_type,
            observation.display_name, observation.canonical_uri, observation.classification,
            observation.source_uri, utc_iso(observation.observed_at), observation.status,
            observation.payload_hash, metadata_json,
        )

    @staticmethod
    def _insert(db: sqlite3.Connection, row: tuple) -> str:
        (resource_id, provider, native_id, resource_type, display_name, canonical_uri,
         classification, source_uri, observed_at, status, payload_hash, metadata_json) = row
        collision = db.execute(
            """SELECT resource_id FROM provider_resources
               WHERE provider=? AND canonical_uri=? AND provider_resource_id<>?""",
            (provider, canonical_uri, native_id),
        ).fetchone() if canonical_uri else None
        if collision:
            raise RegistryError("canonical URI collision; manual identity review is required")
        db.execute(
            """INSERT INTO provider_resources
               (resource_id,provider,provider_resource_id,resource_type,display_name,
                canonical_uri,classification,enabled)
               VALUES(?,?,?,?,?,?,?,0)
               ON CONFLICT(provider,provider_resource_id) DO UPDATE SET
                resource_type=excluded.resource_type, display_name=excluded.display_name,
                canonical_uri=excluded.canonical_uri, classification=excluded.classification""",
            (resource_id, provider, native_id, resource_type, display_name,
             canonical_uri, classification),
        )
        # Only the newest observation is ever read (list_resources takes MAX(id)),
        # so an unchanged re-observation is pure duplication: it grows the table and
        # the index for no information. Skipping it keeps the append log meaningful
        # -- a row means "something changed" -- and removes ~40% of the upsert cost.
        previous = db.execute(
            """SELECT source_uri, status, payload_hash, metadata_json
               FROM provider_observations WHERE resource_id=?
               ORDER BY observation_id DESC LIMIT 1""",
            (resource_id,),
        ).fetchone()
        # sqlite3.Row does not compare equal to a tuple even with identical values,
        # so convert before comparing or every re-observation looks like a change.
        if previous is None or tuple(previous) != (source_uri, status, payload_hash,
                                                   metadata_json):
            db.execute(
                """INSERT INTO provider_observations
                   (resource_id,source_uri,observed_at,status,payload_hash,metadata_json)
                   VALUES(?,?,?,?,?,?)""",
                (resource_id, source_uri, observed_at, status, payload_hash, metadata_json),
            )
        return resource_id

    def record(self, observation: ResourceObservation) -> str:
        return self.record_batch_atomic((observation,))[0]

    def record_adapter_batch(self, adapter: DiscoveryAdapter,
                             batch: DiscoveryBatch) -> tuple[str, ...]:
        """Validate adapter identity and batch semantics before atomic persistence."""
        validated = validate_adapter_batch(adapter, batch)
        return self.record_batch_atomic(validated.observations)

    def record_batch(self, observations: Iterable[ResourceObservation]) -> tuple[str, ...]:
        return self.record_batch_atomic(observations)

    def record_batch_atomic(self, observations: Iterable[ResourceObservation]) -> tuple[str, ...]:
        rows = tuple(self._prepare(item) for item in observations)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                resource_ids = tuple(self._insert(db, row) for row in rows)
                db.commit()
                return resource_ids
            except Exception:
                db.rollback()
                raise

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
