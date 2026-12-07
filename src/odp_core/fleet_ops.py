"""Fleet operations: auto-expiring agent leases, canary-first template rollout, and daily attention queue."""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from odp_core.provider_registry import ProviderRegistry
from odp_core.repo_analyzer import audit_repository_readiness


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(value: datetime) -> str:
    """Normalise to UTC before serialising.

    Leases are compared inside SQLite with plain text ordering. Serialising an
    aware datetime with a non-UTC offset (for example ``+14:00``) breaks that
    ordering: the wall-clock text is later than a UTC instant that is actually
    in the future, so a live lease is wrongly treated as expired and a second
    holder can steal it. Always store UTC.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("lease timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat()


class LeaseManager:
    """Time-bounded, auto-expiring locks so concurrent AI chats never collide or deadlock."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_leases (
                    resource_id TEXT PRIMARY KEY,
                    holder TEXT NOT NULL,
                    acquired_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def acquire_lease(
        self,
        resource_id: str,
        holder: str,
        *,
        ttl_seconds: int = 300,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
            raise ValueError("ttl_seconds must be an integer")
        if ttl_seconds <= 0 or ttl_seconds > 3600:
            raise ValueError("ttl_seconds must be between 1 and 3600")
        current = now or _now_utc()
        now_text = _utc_iso(current)
        expires = current + timedelta(seconds=ttl_seconds)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("DELETE FROM agent_leases WHERE expires_at <= ?", (now_text,))
            row = conn.execute(
                "SELECT holder, expires_at FROM agent_leases WHERE resource_id = ?",
                (resource_id,),
            ).fetchone()
            if row and row[0] != holder:
                return {
                    "acquired": False,
                    "resource_id": resource_id,
                    "held_by": row[0],
                    "expires_at": row[1],
                }
            conn.execute(
                """
                INSERT INTO agent_leases (resource_id, holder, acquired_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(resource_id) DO UPDATE SET
                    holder = excluded.holder,
                    acquired_at = excluded.acquired_at,
                    expires_at = excluded.expires_at
                """,
                (resource_id, holder, now_text, _utc_iso(expires)),
            )
            conn.commit()
        return {
            "acquired": True,
            "resource_id": resource_id,
            "holder": holder,
            "expires_at": _utc_iso(expires),
        }

    def release_lease(self, resource_id: str, holder: str) -> bool:
        with closing(sqlite3.connect(self.db_path)) as conn:
            cur = conn.execute(
                "DELETE FROM agent_leases WHERE resource_id = ? AND holder = ?",
                (resource_id, holder),
            )
            conn.commit()
            return cur.rowcount > 0

    def list_active_leases(self, *, now: datetime | None = None) -> list[dict[str, str]]:
        current = now or _now_utc()
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("DELETE FROM agent_leases WHERE expires_at <= ?", (_utc_iso(current),))
            conn.commit()
            rows = conn.execute(
                "SELECT resource_id, holder, acquired_at, expires_at FROM agent_leases ORDER BY resource_id"
            ).fetchall()
        return [
            {
                "resource_id": r[0],
                "holder": r[1],
                "acquired_at": r[2],
                "expires_at": r[3],
            }
            for r in rows
        ]


def apply_template_canary(
    repo_path: str | Path,
    template_dir: str | Path,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Copy missing standard template files into a single canary repository."""
    repo = Path(repo_path).expanduser().resolve(strict=True)
    tmpl = Path(template_dir).expanduser().resolve(strict=True)
    planned: list[str] = []
    for src in sorted(tmpl.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(tmpl)
        dest = repo / rel
        if not dest.exists():
            planned.append(str(rel))
            if not dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
    return {
        "repository": str(repo),
        "dry_run": dry_run,
        "files_to_add": planned,
    }


def daily_attention_queue(
    registry_db: str | Path,
    *,
    local_paths: list[str | Path] | None = None,
) -> dict[str, Any]:
    """Build a prioritized 'what needs attention today' queue."""
    items: list[dict[str, Any]] = []
    for path in local_paths or []:
        audit = audit_repository_readiness(path)
        if audit["missing"]:
            items.append(
                {
                    "target": audit["root"],
                    "kind": "local_readiness",
                    "score": audit["score"],
                    "missing": audit["missing"],
                }
            )

    if Path(registry_db).exists():
        resources = ProviderRegistry(registry_db).list_resources()
        disabled = [r["display_name"] for r in resources if not r.get("enabled")]
        if disabled:
            items.append(
                {
                    "target": str(registry_db),
                    "kind": "disabled_resources",
                    "count": len(disabled),
                    "sample": disabled[:10],
                }
            )

    return {
        "attention_count": len(items),
        "items": items,
    }
