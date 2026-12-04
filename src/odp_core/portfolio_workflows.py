"""Bounded portfolio intelligence, scan history, task grants and proposal workflow.

This module is a local single-host foundation. It never executes repository code.
Provider writes require a trusted host adapter and a fresh, single-use approval.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .redaction import redact


class WorkflowError(RuntimeError):
    pass


class ScopeDenied(WorkflowError):
    pass


class RevisionConflict(WorkflowError):
    pass


def _now(value: datetime | None = None) -> str:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return current.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("value must be finite JSON data") from exc


def _digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex


class PortfolioWorkflowStore:
    """SQLite store for scans, source snapshots, scoped grants, tasks and proposals."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("workflow store requires a file-backed SQLite database")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > self.SCHEMA_VERSION:
                raise WorkflowError("workflow database schema is newer than this application")
            if version == 0:
                db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE scan_runs(
                  scan_id TEXT PRIMARY KEY, provider TEXT NOT NULL, identity TEXT NOT NULL,
                  started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
                  pages INTEGER NOT NULL DEFAULT 0, discovered INTEGER NOT NULL DEFAULT 0,
                  warnings_json TEXT NOT NULL DEFAULT '[]', error TEXT
                );
                CREATE INDEX idx_scan_runs_recent ON scan_runs(provider,started_at DESC);
                CREATE TABLE scan_items(
                  scan_id TEXT NOT NULL REFERENCES scan_runs(scan_id),
                  native_id TEXT NOT NULL, full_name TEXT NOT NULL,
                  PRIMARY KEY(scan_id,native_id)
                );
                CREATE TABLE repo_snapshots(
                  snapshot_id TEXT PRIMARY KEY, provider TEXT NOT NULL, native_id TEXT NOT NULL,
                  full_name TEXT NOT NULL, revision TEXT NOT NULL, observed_at TEXT NOT NULL,
                  tree_json TEXT NOT NULL, facts_json TEXT NOT NULL, packet_hash TEXT NOT NULL,
                  UNIQUE(provider,native_id,revision)
                );
                CREATE INDEX idx_repo_snapshots_latest
                  ON repo_snapshots(provider,native_id,observed_at DESC);
                CREATE TABLE agent_grants(
                  grant_id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, resource_id TEXT NOT NULL,
                  actions_json TEXT NOT NULL, data_classes_json TEXT NOT NULL,
                  expires_at TEXT NOT NULL, revoked_at TEXT, created_by TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX idx_agent_grants_lookup
                  ON agent_grants(agent_id,resource_id,expires_at);
                CREATE TABLE workflow_tasks(
                  task_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                  objective TEXT NOT NULL, targets_json TEXT NOT NULL, criteria_json TEXT NOT NULL,
                  budget INTEGER NOT NULL, deadline TEXT NOT NULL, status TEXT NOT NULL,
                  version INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX idx_workflow_tasks_owner ON workflow_tasks(owner_id,created_at DESC);
                CREATE TABLE proposals(
                  proposal_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES workflow_tasks(task_id),
                  agent_id TEXT NOT NULL, resource_id TEXT NOT NULL, base_revision TEXT NOT NULL,
                  patch_json TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
                  created_at TEXT NOT NULL, approved_by TEXT, approved_at TEXT,
                  approval_expires_at TEXT, applied_at TEXT, result_json TEXT
                );
                CREATE INDEX idx_proposals_task ON proposals(task_id,created_at);
                CREATE TABLE workflow_audit(
                  sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_json TEXT NOT NULL,
                  previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL
                );
                PRAGMA user_version=1;
                COMMIT;
                """)
            if db.execute("PRAGMA user_version").fetchone()[0] != self.SCHEMA_VERSION:
                raise WorkflowError("workflow database migration failed")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _audit(self, db: sqlite3.Connection, event: Mapping[str, Any], now: datetime | None = None):
        body = {"at": _now(now), **dict(event)}
        previous = db.execute("SELECT event_hash FROM workflow_audit ORDER BY sequence DESC LIMIT 1").fetchone()
        prior = previous["event_hash"] if previous else "GENESIS"
        encoded = _json(body)
        digest = hashlib.sha256((prior + encoded).encode("utf-8")).hexdigest()
        db.execute("INSERT INTO workflow_audit(event_json,previous_hash,event_hash) VALUES(?,?,?)",
                   (encoded, prior, digest))

    def start_scan(self, provider: str, identity: str, now: datetime | None = None) -> str:
        if not provider or not identity or len(provider) > 80 or len(identity) > 200:
            raise ValueError("provider and credential identity are required")
        scan_id = _id("scan")
        with closing(self._connect()) as db:
            db.execute("INSERT INTO scan_runs(scan_id,provider,identity,started_at,status) VALUES(?,?,?,?,?)",
                       (scan_id, provider, identity, _now(now), "running"))
            self._audit(db, {"type": "scan.started", "scan_id": scan_id, "provider": provider}, now)
        return scan_id

    def finish_scan(self, scan_id: str, *, items: Iterable[tuple[str, str]], pages: int,
                    complete: bool, warnings: Iterable[str] = (), error: str | None = None,
                    now: datetime | None = None) -> dict[str, Any]:
        if isinstance(pages, bool) or not isinstance(pages, int) or pages < 0:
            raise ValueError("pages must be a non-negative integer")
        rows = tuple(items)
        if any(not isinstance(native, str) or not native or not isinstance(name, str) or not name
               for native, name in rows):
            raise ValueError("scan item identity is invalid")
        if len({native for native, _ in rows}) != len(rows):
            raise ValueError("scan contains duplicate provider identities")
        warning_list = tuple(str(x)[:500] for x in warnings)
        status = "failed" if error else ("complete" if complete and not warning_list else "partial")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT * FROM scan_runs WHERE scan_id=?", (scan_id,)).fetchone()
            if run is None or run["status"] != "running":
                db.rollback()
                raise WorkflowError("scan is missing or already finalised")
            db.executemany("INSERT INTO scan_items(scan_id,native_id,full_name) VALUES(?,?,?)",
                           ((scan_id, native, name) for native, name in rows))
            db.execute("""UPDATE scan_runs SET finished_at=?,status=?,pages=?,discovered=?,
                       warnings_json=?,error=? WHERE scan_id=?""",
                       (_now(now), status, pages, len(rows), _json(warning_list), error, scan_id))
            # Reconciliation is deliberately informational. Never deactivate unseen resources.
            previous = db.execute("""SELECT scan_id FROM scan_runs WHERE provider=? AND identity=?
                AND status='complete' AND scan_id<>? ORDER BY finished_at DESC LIMIT 1""",
                                  (run["provider"], run["identity"], scan_id)).fetchone()
            renames = []
            if status == "complete" and previous:
                old = {r["native_id"]: r["full_name"] for r in db.execute(
                    "SELECT native_id,full_name FROM scan_items WHERE scan_id=?", (previous["scan_id"],))}
                for native, name in rows:
                    if native in old and old[native].casefold() != name.casefold():
                        renames.append({"provider_id": native, "from": old[native], "to": name})
            self._audit(db, {"type": "scan.finished", "scan_id": scan_id,
                             "status": status, "discovered": len(rows), "renames": renames}, now)
            db.commit()
        return {"scan_id": scan_id, "status": status, "pages": pages,
                "discovered": len(rows), "renames": renames,
                "deletions_inferred": False, "warnings": list(warning_list)}

    def scan_history(self, provider: str, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM scan_runs WHERE provider=? ORDER BY started_at DESC LIMIT ?",
                              (provider, limit)).fetchall()
        return [{**dict(row), "warnings": json.loads(row["warnings_json"])} for row in rows]

    def store_snapshot(self, *, provider: str, native_id: str, full_name: str,
                       revision: str, tree: list[dict[str, Any]], facts: Mapping[str, Any],
                       observed_at: datetime | None = None) -> str:
        if not all(isinstance(x, str) and x for x in (provider, native_id, full_name, revision)):
            raise ValueError("snapshot identity and revision are required")
        sid = _id("snap")
        tree_json, facts_json = _json(tree), _json(dict(facts))
        packet_hash = _digest({"tree": tree, "facts": dict(facts), "revision": revision})
        with closing(self._connect()) as db:
            db.execute("""INSERT INTO repo_snapshots VALUES(?,?,?,?,?,?,?,?,?) 
                ON CONFLICT(provider,native_id,revision) DO UPDATE SET
                full_name=excluded.full_name,observed_at=excluded.observed_at,
                tree_json=excluded.tree_json,facts_json=excluded.facts_json,
                packet_hash=excluded.packet_hash""",
                (sid, provider, native_id, full_name, revision, _now(observed_at),
                 tree_json, facts_json, packet_hash))
            row = db.execute("SELECT snapshot_id FROM repo_snapshots WHERE provider=? AND native_id=? AND revision=?",
                             (provider, native_id, revision)).fetchone()
        return row["snapshot_id"]

    def latest_snapshot(self, provider: str, native_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("""SELECT * FROM repo_snapshots WHERE provider=? AND native_id=?
                ORDER BY observed_at DESC LIMIT 1""", (provider, native_id)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["tree"] = json.loads(result.pop("tree_json"))
        result["facts"] = json.loads(result.pop("facts_json"))
        return result

    def grant_access(self, *, agent_id: str, resource_id: str, actions: Iterable[str],
                     data_classes: Iterable[str], expires_at: datetime, owner_id: str,
                     now: datetime | None = None) -> str:
        actions = tuple(sorted(set(actions)))
        classes = tuple(sorted(set(data_classes)))
        allowed_actions = {"read_metadata", "read_source", "local_analysis", "create_draft",
                           "create_branch", "create_pull_request", "modify_external"}
        allowed_classes = {"public", "internal", "confidential", "restricted"}
        if not agent_id or not resource_id or not owner_id or not actions or not set(actions) <= allowed_actions:
            raise ValueError("grant identity or action scope is invalid")
        if not classes or not set(classes) <= allowed_classes:
            raise ValueError("grant data classification scope is invalid")
        created = _now(now)
        expiry = _now(expires_at)
        if expires_at <= (now or datetime.now(timezone.utc)):
            raise ValueError("grant expiry must be in the future")
        grant_id = _id("grant")
        with closing(self._connect()) as db:
            db.execute("INSERT INTO agent_grants VALUES(?,?,?,?,?,?,?,?,?)",
                       (grant_id, agent_id, resource_id, _json(actions), _json(classes),
                        expiry, None, owner_id, created))
            self._audit(db, {"type": "grant.created", "grant_id": grant_id,
                             "agent_id": agent_id, "resource_id": resource_id,
                             "actions": actions}, now)
        return grant_id

    def revoke_access(self, grant_id: str, owner_id: str, now: datetime | None = None) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE agent_grants SET revoked_at=? "
                "WHERE grant_id=? AND created_by=? AND revoked_at IS NULL",
                (_now(now), grant_id, owner_id),
            ).rowcount
            if changed != 1:
                db.rollback()
                raise WorkflowError("grant does not exist or is already revoked")
            self._audit(db, {"type": "grant.revoked", "grant_id": grant_id, "owner_id": owner_id}, now)
            db.commit()

    def check_access(self, *, agent_id: str, resource_id: str, action: str,
                     data_class: str, now: datetime | None = None) -> bool:
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT * FROM agent_grants WHERE agent_id=? AND resource_id=?
                AND revoked_at IS NULL ORDER BY created_at DESC""", (agent_id, resource_id)).fetchall()
        stamp = _now(now)
        for row in rows:
            if row["expires_at"] <= stamp:
                continue
            if action in json.loads(row["actions_json"]) and data_class in json.loads(row["data_classes_json"]):
                return True
        return False

    def create_task(self, *, owner_id: str, agent_id: str, objective: str,
                    targets: Mapping[str, str], acceptance_criteria: Iterable[str],
                    budget: int, deadline: datetime, now: datetime | None = None) -> str:
        criteria = tuple(acceptance_criteria)
        if not owner_id or not agent_id or not objective or len(objective) > 4000:
            raise ValueError("task identity and objective are required")
        if not targets or len(targets) > 50 or any(not k or not v for k, v in targets.items()):
            raise ValueError("task requires 1 to 50 resource IDs mapped to exact base revisions")
        if not criteria or len(criteria) > 50 or any(not isinstance(x, str) or not x for x in criteria):
            raise ValueError("acceptance criteria are required")
        if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 1_000_000:
            raise ValueError("task budget is outside supported limits")
        if deadline <= (now or datetime.now(timezone.utc)):
            raise ValueError("task deadline must be in the future")
        task_id = _id("task")
        stamp = _now(now)
        with closing(self._connect()) as db:
            for resource_id in targets:
                if not self.check_access(agent_id=agent_id, resource_id=resource_id,
                                         action="local_analysis", data_class="internal", now=now):
                    db.rollback()
                    raise ScopeDenied("agent lacks internal local_analysis grant for a task target")
            db.execute("INSERT INTO workflow_tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (task_id, owner_id, agent_id, objective, _json(dict(targets)),
                        _json(criteria), budget, _now(deadline), "queued", 1, stamp, stamp))
            self._audit(db, {"type": "task.created", "task_id": task_id,
                             "agent_id": agent_id, "targets": sorted(targets)}, now)
        return task_id

    @staticmethod
    def _decode_task(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        result["targets"] = json.loads(result.pop("targets_json"))
        result["acceptance_criteria"] = json.loads(result.pop("criteria_json"))
        return result

    def get_task(self, task_id: str, owner_id: str) -> dict[str, Any]:
        if not task_id or not owner_id:
            raise ValueError("task and owner identities are required")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM workflow_tasks WHERE task_id=? AND owner_id=?",
                (task_id, owner_id),
            ).fetchone()
        if row is None:
            raise WorkflowError("task not found for this owner")
        return self._decode_task(row)

    def list_tasks(self, owner_id: str, *, status: str | None = None,
                   limit: int = 50) -> list[dict[str, Any]]:
        if not owner_id:
            raise ValueError("owner identity is required")
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        allowed = {"queued", "running", "succeeded", "failed", "cancelled"}
        if status is not None and status not in allowed:
            raise ValueError("invalid task status filter")
        with closing(self._connect()) as db:
            if status is None:
                rows = db.execute(
                    "SELECT * FROM workflow_tasks WHERE owner_id=? "
                    "ORDER BY created_at DESC LIMIT ?", (owner_id, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM workflow_tasks WHERE owner_id=? AND status=? "
                    "ORDER BY created_at DESC LIMIT ?", (owner_id, status, limit),
                ).fetchall()
        return [self._decode_task(row) for row in rows]

    def transition_task(self, task_id: str, owner_id: str, *,
                        expected_version: int, status: str,
                        now: datetime | None = None) -> dict[str, Any]:
        transitions = {
            "queued": {"running", "cancelled"},
            "running": {"succeeded", "failed", "cancelled"},
        }
        if not task_id or not owner_id:
            raise ValueError("task and owner identities are required")
        if isinstance(expected_version, bool) or not isinstance(expected_version, int) or expected_version < 1:
            raise ValueError("expected task version must be a positive integer")
        if status not in {"running", "succeeded", "failed", "cancelled"}:
            raise ValueError("invalid target task status")
        stamp = _now(now)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM workflow_tasks WHERE task_id=? AND owner_id=?",
                (task_id, owner_id),
            ).fetchone()
            if row is None:
                db.rollback()
                raise WorkflowError("task not found for this owner")
            current = row["status"]
            if row["version"] != expected_version:
                db.rollback()
                raise RevisionConflict("task version changed; refresh before retrying")
            if status not in transitions.get(current, set()):
                db.rollback()
                raise WorkflowError(f"task cannot transition from {current} to {status}")
            if status == "running" and datetime.fromisoformat(row["deadline"]) <= (
                now or datetime.now(timezone.utc)
            ):
                db.rollback()
                raise WorkflowError("expired task cannot be started")
            updated_version = expected_version + 1
            changed = db.execute(
                "UPDATE workflow_tasks SET status=?,version=?,updated_at=? "
                "WHERE task_id=? AND owner_id=? AND version=?",
                (status, updated_version, stamp, task_id, owner_id, expected_version),
            ).rowcount
            if changed != 1:
                db.rollback()
                raise RevisionConflict("task changed concurrently; refresh before retrying")
            self._audit(db, {
                "type": "task.transitioned", "task_id": task_id, "owner_id": owner_id,
                "from": current, "to": status, "version": updated_version,
            }, now)
            updated = db.execute(
                "SELECT * FROM workflow_tasks WHERE task_id=?", (task_id,)
            ).fetchone()
            db.commit()
        return self._decode_task(updated)

    @staticmethod
    def _safe_patch(patch: Mapping[str, str]) -> dict[str, str]:
        if not isinstance(patch, Mapping) or not patch or len(patch) > 100:
            raise ValueError("proposal must contain 1 to 100 file changes")
        result = {}
        for raw_path, content in patch.items():
            path = PurePosixPath(raw_path)
            if (not isinstance(raw_path, str) or not raw_path or raw_path == "." or path.is_absolute()
                    or any(part in {"", ".", ".."} for part in path.parts)
                    or "\\" in raw_path or "\x00" in raw_path):
                raise ValueError("proposal contains an unsafe repository path")
            if not isinstance(content, str) or len(content.encode("utf-8")) > 256_000:
                raise ValueError("proposal file content must be UTF-8 text under 256 KiB")
            if raw_path in result:
                raise ValueError("duplicate proposal path")
            result[raw_path] = content
        if sum(len(v.encode("utf-8")) for v in result.values()) > 2_000_000:
            raise ValueError("proposal exceeds 2 MiB total content limit")
        return result

    def submit_proposal(self, *, task_id: str, agent_id: str, resource_id: str,
                        base_revision: str, patch: Mapping[str, str],
                        now: datetime | None = None) -> tuple[str, str]:
        safe = self._safe_patch(patch)
        with closing(self._connect()) as db:
            task = db.execute("SELECT * FROM workflow_tasks WHERE task_id=?", (task_id,)).fetchone()
        if not task or task["agent_id"] != agent_id or task["status"] not in {"queued", "running"}:
            raise ScopeDenied("agent is not assigned to an active task")
        targets = json.loads(task["targets_json"])
        if targets.get(resource_id) != base_revision:
            raise RevisionConflict("proposal base revision does not match the task target revision")
        if not self.check_access(agent_id=agent_id, resource_id=resource_id,
                                 action="create_draft", data_class="internal", now=now):
            raise ScopeDenied("agent lacks create_draft grant for this resource")
        body = {"task_id": task_id, "agent_id": agent_id, "resource_id": resource_id,
                "base_revision": base_revision, "patch": safe}
        digest = _digest(body)
        proposal_id = _id("proposal")
        with closing(self._connect()) as db:
            db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (proposal_id, task_id, agent_id, resource_id, base_revision,
                        _json(safe), digest, "pending", _now(now), None, None, None, None, None))
            self._audit(db, {"type": "proposal.submitted", "proposal_id": proposal_id,
                             "task_id": task_id, "resource_id": resource_id,
                             "digest": digest}, now)
        return proposal_id, digest

    def approve_proposal(self, *, proposal_id: str, owner_id: str,
                         expected_digest: str, ttl_seconds: int = 600,
                         now: datetime | None = None) -> None:
        if not owner_id or not 1 <= ttl_seconds <= 3600:
            raise ValueError("owner identity or approval lifetime is invalid")
        stamp = now or datetime.now(timezone.utc)
        expiry = stamp.replace(microsecond=stamp.microsecond) + timedelta(seconds=ttl_seconds)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT p.*,t.owner_id FROM proposals p JOIN workflow_tasks t USING(task_id) WHERE proposal_id=?",
                             (proposal_id,)).fetchone()
            if not row or row["owner_id"] != owner_id or row["status"] != "pending":
                db.rollback()
                raise ScopeDenied("proposal is missing, not pending, or not owned by approver")
            if row["digest"] != expected_digest:
                db.rollback()
                raise ScopeDenied("proposal digest changed; approval rejected")
            db.execute("""UPDATE proposals SET status='approved',approved_by=?,approved_at=?,
                approval_expires_at=? WHERE proposal_id=?""",
                (owner_id, _now(stamp), _now(expiry), proposal_id))
            self._audit(db, {"type": "proposal.approved", "proposal_id": proposal_id,
                             "owner_id": owner_id, "digest": expected_digest}, now)
            db.commit()

    def apply_proposal(self, *, proposal_id: str, current_revision: Callable[[str], str],
                       apply: Callable[[str, str, Mapping[str, str]], Any],
                       now: datetime | None = None) -> dict[str, Any]:
        """Apply through a trusted provider adapter after rechecking grant, approval and revision.

        The callback must implement provider-side compare-and-swap. This method does not
        pass credentials to agents and does not implement a GitHub adapter.
        """
        stamp = now or datetime.now(timezone.utc)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
            if not row or row["status"] != "approved":
                db.rollback()
                raise ScopeDenied("proposal is not approved")
            if row["approval_expires_at"] <= _now(stamp):
                db.execute("UPDATE proposals SET status='expired' WHERE proposal_id=?", (proposal_id,))
                db.commit()
                raise ScopeDenied("proposal approval expired")
            if not self.check_access(agent_id=row["agent_id"], resource_id=row["resource_id"],
                                     action="modify_external", data_class="internal", now=stamp):
                db.rollback()
                raise ScopeDenied("agent lacks modify_external grant")
            if current_revision(row["resource_id"]) != row["base_revision"]:
                db.execute("UPDATE proposals SET status='conflict' WHERE proposal_id=?", (proposal_id,))
                self._audit(db, {"type": "proposal.conflict", "proposal_id": proposal_id}, now)
                db.commit()
                raise RevisionConflict("resource changed after proposal creation")
            patch = json.loads(row["patch_json"])
            # Reserve before external I/O. A crash leaves a non-retryable applying state.
            db.execute("UPDATE proposals SET status='applying' WHERE proposal_id=?", (proposal_id,))
            self._audit(db, {"type": "proposal.applying", "proposal_id": proposal_id}, now)
            db.commit()
        try:
            result = apply(row["resource_id"], row["base_revision"], patch)
        except Exception as exc:
            with closing(self._connect()) as db:
                db.execute("UPDATE proposals SET status='reconciliation_required' WHERE proposal_id=? AND status='applying'",
                           (proposal_id,))
                self._audit(db, {"type": "proposal.reconciliation_required",
                                 "proposal_id": proposal_id, "error_type": type(exc).__name__}, now)
            raise WorkflowError("provider outcome is uncertain; reconcile provider state before retry") from exc
        with closing(self._connect()) as db:
            db.execute("UPDATE proposals SET status='applied',applied_at=?,result_json=? WHERE proposal_id=? AND status='applying'",
                       (_now(stamp), _json(result), proposal_id))
            self._audit(db, {"type": "proposal.applied", "proposal_id": proposal_id,
                             "result_digest": _digest(result)}, now)
        return {"proposal_id": proposal_id, "status": "applied", "result": result}


    def _proposal_status(self, proposal_id: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT status FROM proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
        return row["status"] if row else None

    def audit_valid(self) -> bool:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM workflow_audit ORDER BY sequence").fetchall()
        previous = "GENESIS"
        for row in rows:
            if row["previous_hash"] != previous:
                return False
            expected = hashlib.sha256((previous + row["event_json"]).encode("utf-8")).hexdigest()
            if expected != row["event_hash"]:
                return False
            previous = expected
        return True




class PortfolioWorkflowService:
    """Authenticated facade. The authenticator must derive identity from a trusted host session."""

    def __init__(self, store: PortfolioWorkflowStore,
                 authenticate: Callable[[str], Any]):
        self.store = store
        self._authenticate = authenticate

    def _principal(self, credential: str, role: str) -> str:
        if not isinstance(credential, str) or not credential:
            raise ScopeDenied("authenticated host credential is required")
        principal = self._authenticate(credential)
        if principal is None or not isinstance(getattr(principal, "subject", None), str):
            raise ScopeDenied("authentication failed")
        if role not in getattr(principal, "roles", frozenset()):
            raise ScopeDenied("required owner or agent role is missing")
        return principal.subject

    def grant_access(self, owner_credential: str, **grant: Any) -> str:
        owner_id = self._principal(owner_credential, "owner")
        return self.store.grant_access(owner_id=owner_id, **grant)

    def revoke_access(self, owner_credential: str, grant_id: str,
                      now: datetime | None = None) -> None:
        owner_id = self._principal(owner_credential, "owner")
        self.store.revoke_access(grant_id, owner_id, now)

    def create_task(self, owner_credential: str, **task: Any) -> str:
        owner_id = self._principal(owner_credential, "owner")
        return self.store.create_task(owner_id=owner_id, **task)

    def submit_proposal(self, agent_credential: str, **proposal: Any) -> tuple[str, str]:
        agent_id = self._principal(agent_credential, "agent")
        if proposal.get("agent_id") != agent_id:
            raise ScopeDenied("proposal agent identity does not match authenticated principal")
        return self.store.submit_proposal(**proposal)

    def approve_proposal(self, owner_credential: str, **approval: Any) -> None:
        owner_id = self._principal(owner_credential, "owner")
        self.store.approve_proposal(owner_id=owner_id, **approval)

    def apply_proposal(self, owner_credential: str, **operation: Any) -> dict[str, Any]:
        self._principal(owner_credential, "owner")
        return self.store.apply_proposal(**operation)

    def check_agent_access(self, agent_credential: str, *, resource_id: str,
                           action: str, data_class: str,
                           now: datetime | None = None) -> bool:
        agent_id = self._principal(agent_credential, "agent")
        allowed = self.store.check_access(agent_id=agent_id, resource_id=resource_id,
                                          action=action, data_class=data_class, now=now)
        if not allowed:
            raise ScopeDenied("agent access denied")
        return True




class WorkspaceManager:
    """Materialise agent proposals in a bounded local workspace without running code."""

    def __init__(self, root: str | Path, *, max_files: int = 100, max_bytes: int = 2_000_000):
        self.root = Path(root).expanduser().resolve()
        if not 1 <= max_files <= 100 or not 1 <= max_bytes <= 2_000_000:
            raise ValueError("workspace limits exceed supported bounds")
        self.max_files, self.max_bytes = max_files, max_bytes
        self.root.mkdir(parents=True, exist_ok=True)

    def materialise(self, task_id: str, proposal_id: str,
                    patch: Mapping[str, str]) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", task_id or ""):
            raise ValueError("invalid task ID for workspace path")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", proposal_id or ""):
            raise ValueError("invalid proposal ID for workspace path")
        safe = PortfolioWorkflowStore._safe_patch(patch)
        total = sum(len(value.encode("utf-8")) for value in safe.values())
        if len(safe) > self.max_files or total > self.max_bytes:
            raise WorkflowError("proposal exceeds workspace limits")
        workspace = self.root / task_id / proposal_id
        workspace.mkdir(parents=True, exist_ok=True)
        root_resolved = self.root.resolve()
        for relative, content in safe.items():
            target = workspace.joinpath(*PurePosixPath(relative).parts)
            parent = target.parent
            parent.mkdir(parents=True, exist_ok=True)
            # Reject symlinked path components. This is a local single-user boundary,
            # not a defence against a hostile process racing filesystem operations.
            current = workspace
            for part in PurePosixPath(relative).parts[:-1]:
                current = current / part
                if current.is_symlink():
                    raise WorkflowError("workspace path contains a symlink")
            resolved_parent = parent.resolve()
            if resolved_parent != root_resolved and root_resolved not in resolved_parent.parents:
                raise WorkflowError("workspace path escaped its configured root")
            if target.is_symlink():
                raise WorkflowError("workspace target is a symlink")
            temporary = target.with_name(target.name + ".odp-tmp")
            if temporary.exists() or temporary.is_symlink():
                raise WorkflowError("workspace temporary path already exists")
            temporary.write_text(content, encoding="utf-8", newline="")
            temporary.replace(target)
        return workspace


# Bounded, static repository intelligence. The caller supplies a tree and a read-only
# file callback tied to one immutable commit SHA.
MAX_TREE_ENTRIES = 5000
MAX_FILE_BYTES = 256_000
MAX_TOTAL_BYTES = 2_000_000
IMPORTANT_FILES = (
    "AGENTS.md", "README.md", "pyproject.toml", "requirements.txt", "Pipfile",
    "package.json", "pnpm-lock.yaml", "yarn.lock", "package-lock.json",
    "Cargo.toml", "Cargo.lock", "go.mod", "go.sum", "pom.xml", "build.gradle",
    "build.gradle.kts", "Dockerfile", "Makefile", "tox.ini", "pytest.ini",
    ".python-version",
)


_LANGUAGE_SUFFIXES = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".go": "Go", ".rs": "Rust", ".java": "Java", ".kt": "Kotlin", ".cs": "C#",
    ".cpp": "C++", ".cc": "C++", ".c": "C", ".h": "C/C++", ".hpp": "C++",
    ".rb": "Ruby", ".php": "PHP", ".swift": "Swift", ".sh": "Shell",
}


def _derive_project_signals(entries: Iterable[Mapping[str, Any]],
                            facts: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Derive bounded, evidence-backed project signals without running target code."""
    paths = sorted(
        item["path"] for item in entries
        if isinstance(item.get("path"), str) and item.get("type") == "blob"
        and item.get("mode", "") not in {"120000", "160000"}
    )
    languages = sorted({
        _LANGUAGE_SUFFIXES[PurePosixPath(path).suffix.lower()]
        for path in paths if PurePosixPath(path).suffix.lower() in _LANGUAGE_SUFFIXES
    })
    test_paths = [
        path for path in paths
        if any(part.lower() in {"test", "tests", "spec", "specs"} for part in PurePosixPath(path).parts)
        or re.search(r"(^|/)(test_|.*\\.test\\.|.*\\.spec\\.)", path, re.IGNORECASE)
    ]
    manifests = sorted(
        path for path in facts
        if PurePosixPath(path).name in IMPORTANT_FILES
        or path.endswith((".csproj", ".sln"))
    )
    workflows = sorted(path for path in facts if path.startswith(".github/workflows/"))
    declared_ci_commands: list[dict[str, str]] = []
    test_commands: set[str] = set()
    test_pattern = re.compile(
        r"\\b(test|tests|pytest|unittest|vitest|jest|cargo test|go test|dotnet test|mvn test|gradle test)\\b",
        re.IGNORECASE,
    )
    for path in workflows:
        content = facts[path].get("content", "")
        if not isinstance(content, str):
            continue
        for line in content.splitlines():
            match = re.match(r"^\\s*run:\\s*(.*?)\\s*$", line)
            if not match:
                continue
            command = match.group(1).strip().strip("\\\"'")
            if not command or command in {"|", ">"}:
                continue
            declared_ci_commands.append({"workflow": path, "command": command})
            if test_pattern.search(command):
                test_commands.add(command)

    package_scripts: dict[str, str] = {}
    package = facts.get("package.json", {}).get("content")
    if isinstance(package, str):
        try:
            parsed = json.loads(package)
            scripts = parsed.get("scripts", {}) if isinstance(parsed, dict) else {}
            if isinstance(scripts, dict):
                package_scripts = {
                    key: value for key, value in scripts.items()
                    if isinstance(key, str) and isinstance(value, str)
                }
                for name in package_scripts:
                    if "test" in name.lower():
                        test_commands.add("npm test" if name == "test" else f"npm run {name}")
        except (json.JSONDecodeError, TypeError):
            package_scripts = {}

    setup_hints: list[dict[str, str]] = []
    names = {PurePosixPath(path).name for path in facts}
    if "pyproject.toml" in names:
        setup_hints.append({
            "command": "python -m pip install -e .",
            "basis": "pyproject.toml is present; confirm its build configuration before installing",
            "evidence": "pyproject.toml",
        })
    if "requirements.txt" in names:
        setup_hints.append({
            "command": "python -m pip install -r requirements.txt",
            "basis": "requirements.txt is present; dependencies were not installed",
            "evidence": "requirements.txt",
        })
    if "package.json" in names:
        if "pnpm-lock.yaml" in names:
            command = "pnpm install --frozen-lockfile"
            evidence_path = "pnpm-lock.yaml"
        elif "yarn.lock" in names:
            command = "yarn install --frozen-lockfile"
            evidence_path = "yarn.lock"
        elif "package-lock.json" in names:
            command = "npm ci"
            evidence_path = "package-lock.json"
        else:
            command = "npm install"
            evidence_path = "package.json"
        setup_hints.append({
            "command": command,
            "basis": "package manifest and lockfile signal; installation was not performed",
            "evidence": evidence_path,
        })

    return {
        "languages": languages,
        "manifest_files": manifests,
        "test_paths": sorted(test_paths),
        "ci_workflows": workflows,
        "declared_ci_commands": declared_ci_commands,
        "test_commands": sorted(test_commands),
        "package_scripts": package_scripts,
        "setup_hints": setup_hints,
        "execution_performed": False,
    }


def inspect_repository_tree(tree: Iterable[Mapping[str, Any]],
                            read_file: Callable[[str], str], *,
                            revision: str, max_entries: int = MAX_TREE_ENTRIES,
                            max_file_bytes: int = MAX_FILE_BYTES,
                            max_total_bytes: int = MAX_TOTAL_BYTES) -> dict[str, Any]:
    """Summarise a Git tree and selected manifests without executing repository code."""
    if not revision or not 1 <= max_entries <= MAX_TREE_ENTRIES:
        raise ValueError("revision and bounded entry limit are required")
    entries = list(tree)
    if len(entries) > max_entries:
        raise WorkflowError("repository tree exceeds the configured entry limit")
    files, directories, skipped = [], set(), []
    for item in entries:
        path = item.get("path")
        kind = item.get("type")
        mode = item.get("mode", "")
        if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
            skipped.append("invalid path")
            continue
        parts = PurePosixPath(path).parts
        if any(p in {"", ".", ".."} for p in parts):
            skipped.append("unsafe path")
            continue
        if kind == "tree":
            directories.add(str(PurePosixPath(path).parent))
        elif kind == "blob" and mode not in {"120000", "160000"}:
            size = item.get("size", 0)
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                skipped.append("invalid file size")
                continue
            files.append({"path": path, "size": size, "sha": item.get("sha")})
        else:
            skipped.append("symlink, submodule or unsupported tree entry")
    selected = []
    for item in files:
        path = item["path"]
        base = PurePosixPath(path).name
        if (base in IMPORTANT_FILES or path.startswith(".github/workflows/")
                or path.endswith((".csproj", ".sln", ".toml", ".yml", ".yaml"))):
            selected.append(item)
    selected.sort(key=lambda x: (x["path"] not in IMPORTANT_FILES, x["path"]))
    facts, total = {}, 0
    for item in selected:
        if item["size"] > max_file_bytes or total + item["size"] > max_total_bytes:
            skipped.append("content budget exceeded: " + item["path"])
            continue
        content = read_file(item["path"])
        if not isinstance(content, str):
            skipped.append("non-text file: " + item["path"])
            continue
        encoded = content.encode("utf-8")
        if len(encoded) > max_file_bytes or total + len(encoded) > max_total_bytes:
            skipped.append("content budget exceeded: " + item["path"])
            continue
        safe_content, redaction_labels = redact(content)
        safe_encoded = safe_content.encode("utf-8")
        total += len(encoded)
        facts[item["path"]] = {
            "content": safe_content,
            "sha": item.get("sha"),
            "content_hash": hashlib.sha256(safe_encoded).hexdigest(),
            "source_revision": revision,
            "redaction_labels": list(redaction_labels),
            "redacted": bool(redaction_labels),
        }
    manifests = sorted(p for p in facts if PurePosixPath(p).name in IMPORTANT_FILES
                       or p.startswith(".github/workflows/"))
    signals = _derive_project_signals(entries, facts)
    return {
        "schema_version": 1, "source_revision": revision,
        "tree_entry_count": len(entries), "file_count": len(files),
        "directory_count": len(directories), "selected_files": manifests,
        "files": facts, "total_bytes_read": total,
        "skipped_count": len(skipped), "skipped_reasons": skipped[:100],
        "content_incomplete": bool(skipped),
        "redacted_files": sorted(path for path, item in facts.items() if item["redacted"]),
        "project_signals": signals,
        "test_commands": signals["test_commands"],
        "setup_hints": signals["setup_hints"],
        "execution_performed": False,
        "content_redaction": "Secret-shaped values are redacted before snapshot persistence; this is not a secret scanner.",
        "limitations": ["Static inspection only; dependencies were not installed.",
                        "Declared commands and setup hints are not execution evidence.",
                        "Manifest declarations are evidence, not proof of runtime behaviour."],
    }


def build_context_packet(*, repository: str, revision: str, snapshot: Mapping[str, Any],
                         instructions: str | None = None) -> dict[str, Any]:
    """Create a versioned, evidence-linked JSON packet for a read-only agent."""
    if not repository or not revision:
        raise ValueError("repository and immutable source revision are required")
    files = snapshot.get("files", {})
    evidence = []
    for path, item in sorted(files.items()):
        evidence.append({"path": path, "revision": revision,
                         "blob_sha": item.get("sha"), "content_hash": item.get("content_hash")})
    workflows = snapshot.get("project_signals", {}).get("ci_workflows", [])
    ci_evidence = [
        {"path": path, "revision": revision, "blob_sha": files[path].get("sha"),
         "content_hash": files[path].get("content_hash"),
         "meaning": "CI configuration only; no workflow run result was queried"}
        for path in workflows if path in files
    ]
    return {
        "schema_version": 2, "repository": repository, "source_revision": revision,
        "generated_at": _now(), "instructions": instructions or "Read target AGENTS.md before work.",
        "evidence": evidence, "intelligence": snapshot,
        "project_signals": snapshot.get("project_signals", {}),
        "test_commands": snapshot.get("test_commands", []),
        "setup_hints": snapshot.get("setup_hints", []),
        "ci_evidence": ci_evidence,
        "verification": {
            "source_inspection": "static",
            "repository_code_executed": False,
            "commands_executed": [],
            "live_ci_status_queried": False,
        },
        "known_gaps": [
            "Static inspection cannot establish runtime behaviour or dependency compatibility.",
            "Declared test commands have not been executed.",
            "CI workflow files are configuration evidence, not passing CI evidence.",
        ],
        "unknowns": ["Runtime behaviour", "Installed dependency state", "Unindexed files",
                     "Live CI status", "Environment-specific setup and secrets"],
        "permissions": "This packet grants no resource access or write authority.",
    }
