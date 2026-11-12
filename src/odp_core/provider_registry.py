"""Versioned provider-neutral SQLite resource and observation registry."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict, cast

from .provider_contracts import (
    DiscoveryAdapter,
    DiscoveryBatch,
    ResourceObservation,
    utc_iso,
    validate_adapter_batch,
)

SCHEMA_VERSION = 1
# Written to the user_version slot so opening the wrong database file fails loudly
# instead of producing "no such table" deep inside a later query.
STORE_KIND = "provider_registry"
_USER_VERSION = SCHEMA_VERSION * 100 + 2


class ResourceRow(TypedDict):
    """One current resource plus its latest observation, as returned by list_resources."""

    resource_id: str
    provider: str
    provider_resource_id: str
    resource_type: str
    display_name: str
    canonical_uri: str | None
    classification: str
    enabled: bool
    source_uri: str | None
    observed_at: str | None
    status: str | None
    freshness: str
    payload_hash: str | None
    metadata: dict[str, Any]


class RegistryError(RuntimeError, ValueError):
    """Registry failure.

    Subclasses ValueError so the CLI reports a bad or mismatched database path as a
    usage error rather than escaping as a traceback.
    """


class ProviderRegistry:
    """Append observations and maintain one current resource identity per provider ID."""

    def __init__(
        self, path: str | Path, *, freshness: timedelta = timedelta(hours=24), create: bool = True
    ):
        """Open the registry.

        ``create=False`` opens read-only and refuses to create a missing file. Read
        commands must use it: silently creating an empty database makes a mistyped path
        look like a successful empty inventory.
        """
        if freshness.total_seconds() <= 0:
            raise ValueError("freshness must be positive")
        if not isinstance(create, bool):
            raise TypeError("create must be a boolean")
        self.create = create
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("provider registry requires a file-backed SQLite database")
        if self.create:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        elif not Path(self.path).exists():
            raise RegistryError(f"registry database does not exist: {self.path}")
        self.freshness = freshness
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        if self.create:
            db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        else:
            uri = "file:" + Path(self.path).resolve().as_posix() + "?mode=ro"
            db = sqlite3.connect(uri, timeout=10, isolation_level=None, uri=True)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        if self.create:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        return db

    def _migrate(self) -> None:
        with closing(self._connect()) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, _USER_VERSION):
                raise RegistryError(
                    f"{self.path} is not a provider registry database "
                    f"(user_version={version}); it may belong to another store"
                )
            if version == 0 and not self.create:
                raise RegistryError(f"{self.path} is not a provider registry database")
            if version == 0:
                # Never adopt a foreign SQLite file. An existing database with tables
                # belongs to something else; stamping our schema into it would corrupt
                # both. Only a genuinely empty file may be initialised.
                existing = db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                    " AND name NOT LIKE 'sqlite_%' LIMIT 1"
                ).fetchone()
                if existing is not None:
                    raise RegistryError(
                        f"{self.path} already contains tables but is not a "
                        f"provider_registry database (found {existing['name']!r}); refusing to "
                        f"initialise over it"
                    )
                db.executescript(
                    """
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
                CREATE TABLE IF NOT EXISTS store_identity (
                  kind TEXT PRIMARY KEY, schema_version INTEGER NOT NULL
                );
                INSERT OR REPLACE INTO store_identity(kind,schema_version)
                  VALUES('provider_registry',1);
                PRAGMA user_version=__UV__;
                COMMIT;
                """.replace("__UV__", str(_USER_VERSION))
                )
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version != _USER_VERSION:
                raise RegistryError("provider registry migration did not reach the expected schema")
            row = db.execute("SELECT kind FROM store_identity LIMIT 1").fetchone()
            if row is None or row["kind"] != STORE_KIND:
                raise RegistryError(f"{self.path} is not a provider registry database")

    @staticmethod
    def _resource_id(provider: str, native_id: str) -> str:
        digest = hashlib.sha256((provider + ":" + native_id).encode("utf-8")).hexdigest()[:32]
        return "res_" + digest

    @staticmethod
    def _prepare(observation: ResourceObservation) -> tuple[Any, ...]:
        if not isinstance(observation, ResourceObservation):
            raise TypeError("all items must be ResourceObservation instances")
        metadata_json = json.dumps(
            observation.metadata,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return (
            ProviderRegistry._resource_id(observation.provider, observation.provider_resource_id),
            observation.provider,
            observation.provider_resource_id,
            observation.resource_type,
            observation.display_name,
            observation.canonical_uri,
            observation.classification,
            observation.source_uri,
            utc_iso(observation.observed_at),
            observation.status,
            observation.payload_hash,
            metadata_json,
        )

    @staticmethod
    def _insert(db: sqlite3.Connection, row: tuple[Any, ...]) -> str:
        (
            resource_id,
            provider,
            native_id,
            resource_type,
            display_name,
            canonical_uri,
            classification,
            source_uri,
            observed_at,
            status,
            payload_hash,
            metadata_json,
        ) = row
        collision = (
            db.execute(
                """SELECT resource_id FROM provider_resources
               WHERE provider=? AND canonical_uri=? AND provider_resource_id<>?""",
                (provider, canonical_uri, native_id),
            ).fetchone()
            if canonical_uri
            else None
        )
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
            (
                resource_id,
                provider,
                native_id,
                resource_type,
                display_name,
                canonical_uri,
                classification,
            ),
        )
        db.execute(
            """INSERT INTO provider_observations
               (resource_id,source_uri,observed_at,status,payload_hash,metadata_json)
               VALUES(?,?,?,?,?,?)""",
            (resource_id, source_uri, observed_at, status, payload_hash, metadata_json),
        )
        return cast(str, resource_id)

    def record(self, observation: ResourceObservation) -> str:
        return self.record_batch_atomic((observation,))[0]

    def record_adapter_batch(
        self, adapter: DiscoveryAdapter, batch: DiscoveryBatch
    ) -> tuple[str, ...]:
        """Validate adapter identity and batch semantics before atomic persistence."""
        validated = validate_adapter_batch(adapter, batch)
        return self.record_batch_atomic(validated.observations)

    def record_batch(self, observations: Iterable[ResourceObservation]) -> tuple[str, ...]:
        return self.record_batch_atomic(observations)

    def record_batch_atomic(self, observations: Iterable[ResourceObservation]) -> tuple[str, ...]:
        if not self.create:
            raise RegistryError("registry was opened read-only; writes are refused")
        rows = tuple(self._prepare(item) for item in observations)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                resource_ids = tuple(self._insert(db, row) for row in rows)
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return resource_ids

    def list_resources(self, *, now: datetime | None = None) -> list[ResourceRow]:
        current = now or datetime.now(UTC)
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
        result: list[ResourceRow] = []
        for row in rows:
            observed = row["observed_at"]
            freshness = (
                "unknown"
                if observed is None
                else "current"
                if cutoff <= observed <= current_s
                else "outdated"
            )
            result.append(
                {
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
                }
            )
        return result
