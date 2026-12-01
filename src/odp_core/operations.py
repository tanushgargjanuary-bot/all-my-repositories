"""Single-host operations: consistent SQLite backups, verification and restore."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_FORMAT_VERSION = 1
_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")


class OperationsError(RuntimeError):
    """Raised when an operational action cannot complete safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _integrity(path: Path) -> None:
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("PRAGMA integrity_check").fetchall()
            if rows != [("ok",)]:
                raise OperationsError(f"SQLite integrity check failed: {path.name}")
    except sqlite3.Error as exc:
        raise OperationsError(f"SQLite database is not readable: {path.name}") from exc


def health_check(databases: Mapping[str, str | Path]) -> dict[str, Any]:
    """Check file presence and SQLite integrity. Never changes database contents."""
    checks = []
    for name, raw_path in sorted(databases.items()):
        if not _NAME.fullmatch(name):
            raise ValueError(f"invalid database name: {name!r}")
        path = Path(raw_path)
        item = {"name": name, "present": path.is_file(), "integrity": "unknown"}
        if item["present"]:
            try:
                _integrity(path)
                item["integrity"] = "ok"
            except OperationsError:
                item["integrity"] = "failed"
        checks.append(item)
    return {
        "healthy": bool(checks) and all(x["present"] and x["integrity"] == "ok" for x in checks),
        "checked_at": datetime.now(UTC).isoformat(),
        "databases": checks,
    }


def create_backup(databases: Mapping[str, str | Path], destination: str | Path) -> Path:
    """Create verified, consistent SQLite snapshots and a checksum manifest.

    The destination must not exist. The SQLite backup API includes committed WAL
    state and does not copy a live database file byte-for-byte.
    """
    if not databases:
        raise ValueError("at least one database is required")
    target = Path(destination)
    if target.exists():
        raise FileExistsError("backup destination already exists")
    names = list(databases)
    if len(set(names)) != len(names) or any(not _NAME.fullmatch(n) for n in names):
        raise ValueError("database names must be unique safe identifiers")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    entries = []
    try:
        for name, raw_source in sorted(databases.items()):
            source = Path(raw_source)
            if not source.is_file():
                raise OperationsError(f"source database is missing: {name}")
            output = staging / f"{name}.sqlite3"
            try:
                with (
                    closing(
                        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
                    ) as src,
                    closing(sqlite3.connect(output)) as dst,
                ):
                    src.backup(dst)
                    result = dst.execute("PRAGMA integrity_check").fetchall()
                    if result != [("ok",)]:
                        raise OperationsError(f"backup integrity check failed: {name}")
                    version = int(dst.execute("PRAGMA user_version").fetchone()[0])
            except sqlite3.Error as exc:
                raise OperationsError(f"could not back up database: {name}") from exc
            entries.append(
                {
                    "name": name,
                    "file": output.name,
                    "sha256": _sha256(output),
                    "size_bytes": output.stat().st_size,
                    "user_version": version,
                }
            )
        manifest = {
            "format_version": _FORMAT_VERSION,
            "created_at": datetime.now(UTC).isoformat(),
            "databases": entries,
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(staging, target)
        return target
    except Exception:
        import shutil

        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backup(backup_dir: str | Path) -> dict[str, Any]:
    root = Path(backup_dir)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OperationsError("backup manifest is missing or invalid") from exc
    if manifest.get("format_version") != _FORMAT_VERSION or not isinstance(
        manifest.get("databases"), list
    ):
        raise OperationsError("unsupported backup manifest")
    seen = set()
    verified = []
    for item in manifest["databases"]:
        if not isinstance(item, dict):
            raise OperationsError("invalid manifest entry")
        name, filename = item.get("name"), item.get("file")
        if (
            not isinstance(name, str)
            or not _NAME.fullmatch(name)
            or filename != f"{name}.sqlite3"
            or name in seen
        ):
            raise OperationsError("unsafe or duplicate manifest path")
        seen.add(name)
        path = root / filename
        if (
            not path.is_file()
            or path.stat().st_size != item.get("size_bytes")
            or _sha256(path) != item.get("sha256")
        ):
            raise OperationsError(f"backup checksum or size mismatch: {name}")
        _integrity(path)
        verified.append(name)
    if not verified:
        raise OperationsError("backup contains no databases")
    return {"valid": True, "databases": verified, "created_at": manifest.get("created_at")}


def restore_backup(backup_dir: str | Path, destination_dir: str | Path) -> list[Path]:
    """Restore verified snapshots into a new directory; never overwrite existing data."""
    verify_backup(backup_dir)
    target = Path(destination_dir)
    if target.exists():
        raise FileExistsError("restore destination already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.restore.", dir=target.parent))
    restored = []
    try:
        manifest = json.loads((Path(backup_dir) / "manifest.json").read_text(encoding="utf-8"))
        for item in manifest["databases"]:
            source = Path(backup_dir) / item["file"]
            output = staging / item["file"]
            with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(output)) as dst:
                src.backup(dst)
            _integrity(output)
            if _sha256(output) != item["sha256"]:
                raise OperationsError(f"restored database differs from snapshot: {item['name']}")
            restored.append(target / item["file"])
        os.replace(staging, target)
        return restored
    except Exception:
        import shutil

        shutil.rmtree(staging, ignore_errors=True)
        raise


def _rows(path: str | Path, query: str) -> list[dict[str, Any]]:
    database = Path(path)
    if not database.is_file():
        raise OperationsError(f"database is missing: {database.name}")
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query).fetchall()]
    except sqlite3.Error as exc:
        raise OperationsError(f"could not inspect database: {database.name}") from exc


def consistency_check(
    *,
    security_db: str | Path,
    registry_db: str | Path,
    orchestration_db: str | Path,
    intelligence_db: str | Path,
) -> dict[str, Any]:
    """Read-only cross-store checks. Reports drift; never repairs or deletes data.

    The registry is read through ``ProviderRegistry`` rather than raw SQL: that module owns
    its schema (``provider_resources``), and querying a guessed table name is how this
    check silently disagreed with the database the CLI actually creates.
    """
    from .provider_registry import ProviderRegistry, RegistryError

    for path in (security_db, registry_db, orchestration_db, intelligence_db):
        _integrity(Path(path))
    findings: list[dict[str, Any]] = []
    try:
        registry_rows = ProviderRegistry(registry_db, create=False).list_resources()
    except RegistryError as exc:
        # A file that is not a provider registry is a failed preflight, not a crash.
        raise OperationsError(f"could not inspect database: {Path(registry_db).name}") from exc
    resources = {str(row["resource_id"]) for row in registry_rows}
    secured = {r["resource_id"] for r in _rows(security_db, "SELECT resource_id FROM resources")}
    for missing in sorted(resources - secured):
        findings.append({"kind": "resource_missing_security_record", "resource_id": missing})
    for stale in sorted(secured - resources):
        findings.append({"kind": "security_resource_missing_registry_record", "resource_id": stale})
    tasks = _rows(orchestration_db, "SELECT task_id,agent_id,status FROM tasks")
    agents = {r["agent_id"] for r in _rows(orchestration_db, "SELECT agent_id FROM agents")}
    grants = {r["task_id"] for r in _rows(security_db, "SELECT task_id FROM grants")}
    for task in tasks:
        if task["agent_id"] not in agents:
            findings.append({"kind": "task_missing_agent", "task_id": task["task_id"]})
        if task["status"] in {"queued", "running"} and task["task_id"] not in grants:
            findings.append(
                {"kind": "active_task_missing_security_grant", "task_id": task["task_id"]}
            )
    actions = _rows(
        orchestration_db,
        "SELECT action_id,task_id,resource_id,status,created_at,updated_at FROM action_runs",
    )
    locks = {
        r["action_id"]: r["resource_id"]
        for r in _rows(orchestration_db, "SELECT action_id,resource_id FROM resource_locks")
    }
    action_ids = {a["action_id"] for a in actions}
    for action in actions:
        lock_resource = locks.get(action["action_id"])
        if action["status"] in {"running", "reconciliation_required"}:
            if lock_resource is None:
                findings.append(
                    {
                        "kind": "active_action_missing_resource_lock",
                        "action_id": action["action_id"],
                    }
                )
            elif lock_resource != action["resource_id"]:
                findings.append(
                    {"kind": "action_lock_resource_mismatch", "action_id": action["action_id"]}
                )
        elif lock_resource is not None:
            findings.append(
                {"kind": "terminal_action_retains_resource_lock", "action_id": action["action_id"]}
            )
    for action_id, resource_id in locks.items():
        if action_id not in action_ids:
            findings.append(
                {"kind": "orphan_resource_lock", "action_id": action_id, "resource_id": resource_id}
            )
    knowledge_resources = {
        r["resource_id"]
        for r in _rows(intelligence_db, "SELECT DISTINCT resource_id FROM knowledge_entries")
    }
    for missing in sorted(knowledge_resources - resources):
        findings.append(
            {"kind": "knowledge_resource_missing_registry_record", "resource_id": missing}
        )
    for link in _rows(
        intelligence_db,
        "SELECT relationship_id,source_resource_id,target_resource_id FROM project_relationships",
    ):
        if (
            link["source_resource_id"] not in resources
            or link["target_resource_id"] not in resources
        ):
            findings.append(
                {
                    "kind": "relationship_endpoint_missing_registry_record",
                    "relationship_id": link["relationship_id"],
                }
            )
    unresolved = [
        {
            "action_id": a["action_id"],
            "task_id": a["task_id"],
            "resource_id": a["resource_id"],
            "status": a["status"],
            "created_at": a["created_at"],
            "updated_at": a["updated_at"],
            "lock_held": a["action_id"] in locks,
        }
        for a in actions
        if a["status"] in {"running", "reconciliation_required"}
    ]
    return {
        "healthy": not findings and not unresolved,
        "findings": findings,
        "unresolved_actions": unresolved,
        "note": (
            "Read-only report. Verify provider state independently before retrying "
            "or releasing a lock."
        ),
    }


def _nonempty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def resolve_interrupted_action(
    *,
    orchestration_db: str | Path,
    security_db: str | Path,
    action_id: str,
    outcome: str,
    observed_revision: str,
    evidence: str,
    operator_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record an operator-verified outcome. This function never contacts a provider.

    The orchestration store owns its own schema, so this function goes through its
    public API rather than writing ``action_runs``, ``resource_locks`` or
    ``operator_resolutions`` directly. The audit trail is written around the state
    change: a request is recorded only once the action is confirmed reconcilable, so a
    rejected call does not leave a misleading "requested" entry behind.
    """
    from .orchestration import OrchestrationStore, TaskConflict
    from .security_store import SecurityStore

    if outcome not in {"succeeded", "failed"}:
        raise ValueError("outcome must be succeeded or failed")
    if not all(_nonempty_text(v) for v in (action_id, observed_revision, evidence, operator_id)):
        raise ValueError("action, revision, evidence and operator identity are required")
    current = now or datetime.now(UTC)
    stamp = current.astimezone(UTC).isoformat(timespec="microseconds")
    if not Path(orchestration_db).is_file():
        raise OperationsError("orchestration database is missing")

    store = OrchestrationStore(orchestration_db)
    if store.recoverable_action(action_id) is None:
        raise OperationsError("action is not awaiting reconciliation")
    audit = SecurityStore(security_db)
    audit.append_audit(
        {
            "event": "action_resolution_requested",
            "action_id": action_id,
            "outcome": outcome,
            "observed_revision": observed_revision,
            "evidence": evidence,
            "operator_id": operator_id,
            "occurred_at": stamp,
        }
    )
    try:
        resolved = store.resolve_action(
            action_id=action_id,
            outcome=outcome,
            observed_revision=observed_revision,
            evidence=evidence,
            operator_id=operator_id,
            now=current,
        )
    except sqlite3.IntegrityError as exc:
        raise OperationsError("action already has an operator resolution") from exc
    except TaskConflict as exc:
        raise OperationsError(str(exc)) from exc
    audit.append_audit(
        {
            "event": "action_resolution_recorded",
            "action_id": action_id,
            "outcome": outcome,
            "observed_revision": observed_revision,
            "evidence": evidence,
            "operator_id": operator_id,
            "occurred_at": stamp,
        }
    )
    return {
        "action_id": action_id,
        "outcome": outcome,
        "resource_lock_released": True,
        "operator_id": operator_id,
        "resolved_at": resolved["resolved_at"],
    }
