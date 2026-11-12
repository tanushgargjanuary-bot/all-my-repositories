"""Evidence-backed project profiles and append-only project knowledge."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any


class ClaimStatus(StrEnum):
    VERIFIED = "verified"
    OBSERVED = "observed"
    INFERRED = "inferred"
    UNKNOWN = "unknown"
    OUTDATED = "outdated"


class KnowledgeKind(StrEnum):
    DECISION = "decision"
    INVESTIGATION = "investigation"
    LESSON = "lesson"
    FAILURE = "failure"


class RelationshipKind(StrEnum):
    DEPENDS_ON = "depends_on"
    RELATED_TO = "related_to"
    DUPLICATES = "duplicates"
    REPLACES = "replaces"
    BLOCKED_BY = "blocked_by"


def _aware(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True, slots=True)
class Evidence:
    evidence_id: str
    source_url: str
    observed_at: str
    content_hash: str
    source_revision: str | None = None


@dataclass(frozen=True, slots=True)
class Claim:
    key: str
    value: Any
    status: ClaimStatus
    evidence_ids: tuple[str, ...] = ()
    confidence: float | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectProfile:
    resource_id: str
    provider: str
    name: str
    generated_at: str
    freshness: str
    claims: tuple[Claim, ...]
    evidence: tuple[Evidence, ...]


def build_project_profile(
    resource: dict[str, Any],
    *,
    now: datetime | None = None,
    freshness: timedelta = timedelta(hours=24),
) -> ProjectProfile:
    """Build a profile from one registry row. Missing evidence stays unknown."""
    current = now or datetime.now(UTC)
    current_s = _aware(current)
    if freshness.total_seconds() <= 0:
        raise ValueError("freshness must be positive")
    observed = resource.get("observed_at")
    evidence: tuple[Evidence, ...] = ()
    status, freshness_state = ClaimStatus.UNKNOWN, "unknown"
    if observed and resource.get("payload_hash") and resource.get("url"):
        observed_dt = datetime.fromisoformat(observed)
        _aware(observed_dt)
        evidence_id = (
            "ev_"
            + hashlib.sha256(
                (
                    str(resource["url"]) + "|" + observed + "|" + str(resource["payload_hash"])
                ).encode()
            ).hexdigest()[:24]
        )
        evidence = (
            Evidence(
                evidence_id,
                str(resource["url"]),
                observed,
                str(resource["payload_hash"]),
                resource.get("source_revision"),
            ),
        )
        age = current.astimezone(UTC) - observed_dt.astimezone(UTC)
        if timedelta(0) <= age <= freshness:
            status, freshness_state = ClaimStatus.OBSERVED, "current"
        else:
            status, freshness_state = ClaimStatus.OUTDATED, "outdated"
    ids = tuple(item.evidence_id for item in evidence)
    claims = []
    for key in ("description", "default_branch", "archived", "visibility", "classification"):
        value = resource.get(key)
        claim_status = status if value is not None else ClaimStatus.UNKNOWN
        claims.append(
            Claim(
                key,
                value,
                claim_status,
                ids if value is not None else (),
                None,
                None if value is not None else "No source value is available",
            )
        )
    claims.extend(
        (
            Claim(
                "project_purpose",
                None,
                ClaimStatus.UNKNOWN,
                reason="Repository metadata does not establish purpose",
            ),
            Claim(
                "architecture",
                None,
                ClaimStatus.UNKNOWN,
                reason="Source structure has not been inspected",
            ),
            Claim(
                "test_health",
                None,
                ClaimStatus.UNKNOWN,
                reason="No test execution evidence is available",
            ),
            Claim(
                "security_health",
                None,
                ClaimStatus.UNKNOWN,
                reason="No security assessment evidence is available",
            ),
        )
    )
    return ProjectProfile(
        str(resource["resource_id"]),
        str(resource["provider"]),
        str(resource["full_name"]),
        current_s,
        freshness_state,
        tuple(claims),
        evidence,
    )


def _nonempty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


class ProjectIntelligenceStore:
    """SQLite store for evidence, knowledge entries and typed project links."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("intelligence store requires a file-backed SQLite database")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS project_evidence (
              evidence_id TEXT PRIMARY KEY, resource_id TEXT NOT NULL, source_url TEXT NOT NULL,
              observed_at TEXT NOT NULL, content_hash TEXT NOT NULL, source_revision TEXT);
            CREATE TABLE IF NOT EXISTS knowledge_entries (
              entry_id TEXT PRIMARY KEY, resource_id TEXT NOT NULL, kind TEXT NOT NULL,
              title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL,
              created_by TEXT NOT NULL, evidence_ids TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS project_relationships (
              relationship_id TEXT PRIMARY KEY, source_resource_id TEXT NOT NULL,
              target_resource_id TEXT NOT NULL, kind TEXT NOT NULL, created_at TEXT NOT NULL,
              created_by TEXT NOT NULL, note TEXT NOT NULL,
              UNIQUE(source_resource_id,target_resource_id,kind));
            CREATE INDEX IF NOT EXISTS idx_knowledge_resource
              ON knowledge_entries(resource_id,created_at);
            """)

    def record_profile_evidence(self, profile: ProjectProfile) -> int:
        if not profile.resource_id or not profile.evidence:
            return 0
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            for item in profile.evidence:
                db.execute(
                    "INSERT OR IGNORE INTO project_evidence VALUES(?,?,?,?,?,?)",
                    (
                        item.evidence_id,
                        profile.resource_id,
                        item.source_url,
                        item.observed_at,
                        item.content_hash,
                        item.source_revision,
                    ),
                )
            db.commit()
        return len(profile.evidence)

    def add_knowledge(
        self,
        resource_id: str,
        kind: KnowledgeKind | str,
        title: str,
        body: str,
        *,
        created_by: str,
        evidence_ids: tuple[str, ...] = (),
        created_at: datetime | None = None,
    ) -> str:
        try:
            kind = KnowledgeKind(kind)
        except ValueError as exc:
            raise ValueError("unsupported knowledge kind") from exc
        if not all(_nonempty_text(x) for x in (resource_id, title, body, created_by)):
            raise ValueError("resource, title, body and creator are required")
        if len(title) > 300 or len(body) > 20000:
            raise ValueError("knowledge entry exceeds size limit")
        timestamp = _aware(created_at or datetime.now(UTC))
        entry_id = (
            "kn_"
            + hashlib.sha256(
                (
                    resource_id
                    + "|"
                    + kind.value
                    + "|"
                    + title
                    + "|"
                    + timestamp
                    + "|"
                    + created_by
                ).encode()
            ).hexdigest()[:24]
        )
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            for evidence_id in evidence_ids:
                row = db.execute(
                    "SELECT 1 FROM project_evidence WHERE evidence_id=? AND resource_id=?",
                    (evidence_id, resource_id),
                ).fetchone()
                if row is None:
                    db.rollback()
                    raise ValueError("knowledge evidence must exist for the same resource")
            db.execute(
                "INSERT INTO knowledge_entries VALUES(?,?,?,?,?,?,?,?)",
                (
                    entry_id,
                    resource_id,
                    kind.value,
                    title.strip(),
                    body.strip(),
                    timestamp,
                    created_by.strip(),
                    _json(sorted(set(evidence_ids))),
                ),
            )
            db.commit()
        return entry_id

    def add_relationship(
        self,
        source_resource_id: str,
        target_resource_id: str,
        kind: RelationshipKind | str,
        *,
        created_by: str,
        note: str = "",
        created_at: datetime | None = None,
    ) -> str:
        try:
            kind = RelationshipKind(kind)
        except ValueError as exc:
            raise ValueError("unsupported relationship kind") from exc
        if not source_resource_id.strip() or not target_resource_id.strip():
            raise ValueError("both resource IDs are required")
        if source_resource_id == target_resource_id:
            raise ValueError("self relationships are not allowed")
        if not created_by.strip() or len(note) > 2000:
            raise ValueError("creator is required and note must be at most 2000 characters")
        rid = (
            "rel_"
            + hashlib.sha256(
                (source_resource_id + "|" + target_resource_id + "|" + kind.value).encode()
            ).hexdigest()[:24]
        )
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO project_relationships VALUES(?,?,?,?,?,?,?)",
                (
                    rid,
                    source_resource_id,
                    target_resource_id,
                    kind.value,
                    _aware(created_at or datetime.now(UTC)),
                    created_by.strip(),
                    note,
                ),
            )
        return rid

    def list_knowledge(self, resource_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM knowledge_entries WHERE resource_id=? ORDER BY created_at,entry_id",
                (resource_id,),
            ).fetchall()
        return [{**dict(row), "evidence_ids": json.loads(row["evidence_ids"])} for row in rows]

    def list_relationships(self, resource_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM project_relationships"
                " WHERE source_resource_id=? OR target_resource_id=?"
                " ORDER BY created_at,relationship_id",
                (resource_id, resource_id),
            ).fetchall()
        return [dict(row) for row in rows]
