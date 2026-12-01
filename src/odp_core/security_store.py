"""Durable security state backed by SQLite.

This store is a local single-host control plane. It is not a distributed lock
service. Protect the database file and its backups at the operating-system level.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import AUTOMATIC_ACTIONS


def _utc(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _parse(value: str) -> datetime:
    """Parse a stored timestamp and normalise it to UTC.

    Rows are always written through :func:`_utc`, but parsing instead of comparing
    strings keeps expiry checks correct if a row was written by an older build or an
    external tool with a different (still valid) ISO-8601 precision.
    """
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("stored timestamps must be timezone-aware")
    return parsed.astimezone(UTC)


def canonical_json(value: Any) -> bytes:
    """Stable UTF-8 encoding for supported JSON values."""
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("request data must be finite, JSON-serialisable data") from exc


def request_digest(
    *, task_id: str, actor_id: str, resource_id: str, action: str, payload: Any, cost_units: int
) -> str:
    identity_fields: tuple[object, ...] = (task_id, actor_id, resource_id, action)
    if not all(isinstance(x, str) and x for x in identity_fields):
        raise ValueError("request identity fields are required")
    raw_cost: object = cost_units
    if isinstance(raw_cost, bool) or not isinstance(raw_cost, int) or raw_cost < 0:
        raise ValueError("cost_units must be a non-negative integer")
    body = {
        "task_id": task_id,
        "actor_id": actor_id,
        "resource_id": resource_id,
        "action": action,
        "payload": payload,
        "cost_units": cost_units,
    }
    return "sha256:" + hashlib.sha256(canonical_json(body)).hexdigest()


def approval_signature(
    *,
    key: bytes,
    approval_id: str,
    approver_id: str,
    task_id: str,
    actor_id: str,
    resource_id: str,
    action: str,
    digest: str,
    expires_at: datetime,
) -> str:
    if len(key) < 32:
        raise ValueError("approval signing keys must contain at least 32 bytes")
    body = {
        "approval_id": approval_id,
        "approver_id": approver_id,
        "task_id": task_id,
        "actor_id": actor_id,
        "resource_id": resource_id,
        "action": action,
        "request_digest": digest,
        "expires_at": _utc(expires_at),
    }
    return hmac.new(key, canonical_json(body), hashlib.sha256).hexdigest()


class SecurityStore:
    """SQLite store for grants, signed approvals and hash-chained audit events."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("durable security state requires a file-backed SQLite database")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        if self.path != ":memory:":
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS grants (
              task_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL,
              grant_json TEXT NOT NULL, expires_at TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS resources (
              resource_id TEXT PRIMARY KEY, classification TEXT NOT NULL,
              active INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS approvals (
              approval_id TEXT PRIMARY KEY, approver_id TEXT NOT NULL,
              task_id TEXT NOT NULL, actor_id TEXT NOT NULL,
              resource_id TEXT NOT NULL, action TEXT NOT NULL,
              request_digest TEXT NOT NULL, expires_at TEXT NOT NULL,
              signature TEXT NOT NULL, consumed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_events (
              sequence INTEGER PRIMARY KEY AUTOINCREMENT,
              event_json TEXT NOT NULL, previous_hash TEXT NOT NULL,
              event_hash TEXT NOT NULL UNIQUE
            );
            CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task_id);
            """)

    def put_resource(self, resource_id: str, classification: str, active: bool = True) -> None:
        if not resource_id or classification not in {
            "public",
            "internal",
            "confidential",
            "restricted",
        }:
            raise ValueError("invalid resource identity or classification")
        with closing(self._connect()) as db:
            db.execute(
                """INSERT INTO resources(resource_id,classification,active) VALUES(?,?,?)
              ON CONFLICT(resource_id) DO UPDATE SET classification=excluded.classification,
              active=excluded.active""",
                (resource_id, classification, int(active)),
            )

    def get_resource(self, resource_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT resource_id,classification,active FROM resources WHERE resource_id=?",
                (resource_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "resource_id": row["resource_id"],
            "classification": row["classification"],
            "active": bool(row["active"]),
        }

    def put_grant(
        self,
        task_id: str,
        actor_id: str,
        grant: dict[str, Any],
        expires_at: datetime,
        now: datetime | None = None,
    ) -> None:
        if not task_id or not actor_id:
            raise ValueError("task_id and actor_id are required")
        if not isinstance(grant, dict):
            raise TypeError("grant must be a mapping")
        declared = grant.get("automatic_actions", [])
        if not isinstance(declared, list):
            raise TypeError("grant automatic_actions must be a list")
        unsafe = sorted({str(item) for item in declared if str(item) not in AUTOMATIC_ACTIONS})
        if unsafe:
            # Fail at write time as well as at decision time: a grant that tries to
            # exempt a high-risk action is a bug or an attack, not a valid grant.
            raise ValueError(
                "grant cannot mark these actions as approval-exempt: " + ", ".join(unsafe)
            )
        expiry = _utc(expires_at)
        created = _utc(now or datetime.now(UTC))
        with closing(self._connect()) as db:
            db.execute(
                """INSERT INTO grants VALUES(?,?,?,?,?)
              ON CONFLICT(task_id) DO UPDATE SET actor_id=excluded.actor_id,
              grant_json=excluded.grant_json, expires_at=excluded.expires_at,
              created_at=excluded.created_at""",
                (task_id, actor_id, canonical_json(grant).decode(), expiry, created),
            )

    def get_grant(self, task_id: str, now: datetime | None = None) -> dict[str, Any] | None:
        current = now or datetime.now(UTC)
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM grants WHERE task_id=?", (task_id,)).fetchone()
        if row is None or current.astimezone(UTC) >= _parse(row["expires_at"]):
            return None
        return {
            "task_id": row["task_id"],
            "actor_id": row["actor_id"],
            "grant": json.loads(row["grant_json"]),
            "expires_at": row["expires_at"],
        }

    def issue_approval(
        self,
        *,
        approval_id: str,
        approver_id: str,
        task_id: str,
        actor_id: str,
        resource_id: str,
        action: str,
        digest: str,
        expires_at: datetime,
        signature: str,
    ) -> None:
        if not all(
            (approval_id, approver_id, task_id, actor_id, resource_id, action, digest, signature)
        ):
            raise ValueError("all approval fields are required")
        with closing(self._connect()) as db:
            db.execute(
                """INSERT INTO approvals
              (approval_id,approver_id,task_id,actor_id,resource_id,action,
               request_digest,expires_at,signature,consumed_at)
              VALUES(?,?,?,?,?,?,?,?,?,NULL)""",
                (
                    approval_id,
                    approver_id,
                    task_id,
                    actor_id,
                    resource_id,
                    action,
                    digest,
                    _utc(expires_at),
                    signature,
                ),
            )

    def consume_approval(
        self,
        *,
        approval_id: str,
        approver_id: str,
        task_id: str,
        actor_id: str,
        resource_id: str,
        action: str,
        digest: str,
        signature: str,
        trusted_keys: dict[str, bytes],
        now: datetime | None = None,
    ) -> bool:
        """Verify and consume once in one IMMEDIATE transaction."""
        current = (now or datetime.now(UTC)).astimezone(UTC)
        key = trusted_keys.get(approver_id)
        if key is None:
            return False
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
            if (
                row is None
                or row["consumed_at"] is not None
                or current >= _parse(row["expires_at"])
            ):
                db.rollback()
                return False
            expected = approval_signature(
                key=key,
                approval_id=row["approval_id"],
                approver_id=row["approver_id"],
                task_id=row["task_id"],
                actor_id=row["actor_id"],
                resource_id=row["resource_id"],
                action=row["action"],
                digest=row["request_digest"],
                expires_at=_parse(row["expires_at"]),
            )
            exact = (
                row["approver_id"] == approver_id
                and row["task_id"] == task_id
                and row["actor_id"] == actor_id
                and row["resource_id"] == resource_id
                and row["action"] == action
                and row["request_digest"] == digest
                and hmac.compare_digest(expected, row["signature"])
                and hmac.compare_digest(row["signature"], signature)
            )
            if not exact:
                db.rollback()
                return False
            changed = db.execute(
                """UPDATE approvals SET consumed_at=?
              WHERE approval_id=? AND consumed_at IS NULL""",
                (_utc(current), approval_id),
            ).rowcount
            if changed != 1:
                db.rollback()
                return False
            db.commit()
            return True

    def append_audit(self, event: dict[str, Any]) -> str:
        encoded = canonical_json(event).decode("utf-8")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT event_hash FROM audit_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            previous_hash = previous["event_hash"] if previous else "0" * 64
            digest = hashlib.sha256((previous_hash + encoded).encode("utf-8")).hexdigest()
            db.execute(
                "INSERT INTO audit_events(event_json,previous_hash,event_hash) VALUES(?,?,?)",
                (encoded, previous_hash, digest),
            )
            db.commit()
        return digest

    def verify_audit_chain(self) -> bool:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT event_json,previous_hash,event_hash FROM audit_events ORDER BY sequence"
            ).fetchall()
        previous = "0" * 64
        for row in rows:
            if row["previous_hash"] != previous:
                return False
            expected = hashlib.sha256((previous + row["event_json"]).encode("utf-8")).hexdigest()
            if not hmac.compare_digest(expected, row["event_hash"]):
                return False
            previous = row["event_hash"]
        return True

    def audit_count(self) -> int:
        with closing(self._connect()) as db:
            return int(db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0])
