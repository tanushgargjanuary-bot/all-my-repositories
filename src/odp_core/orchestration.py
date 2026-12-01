"""Bounded agent task management and adapter-mediated execution.

Authentication is injected by a trusted host. The package ships no production
identity provider, credential store, sandbox or external provider adapter.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, cast

from .errors import ODPError, PolicyDenied
from .secure_authorizer import SecureAuthorizer
from .security_store import SecurityStore, canonical_json


class AuthenticationError(ODPError):
    pass


class TaskConflict(ODPError):
    pass


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    roles: frozenset[str]


class Authenticator(Protocol):
    def authenticate(self, credential: str) -> Principal: ...


class AgentSpec(Protocol):
    agent_id: str
    provider: str
    capabilities: tuple[str, ...]
    actions: tuple[str, ...]
    resource_ids: tuple[str, ...]
    max_cost_units: int
    max_runtime_seconds: int
    max_concurrency: int


@dataclass(frozen=True, slots=True)
class AgentRegistration:
    agent_id: str
    provider: str
    capabilities: tuple[str, ...]
    actions: tuple[str, ...]
    resource_ids: tuple[str, ...]
    max_cost_units: int = 10
    max_runtime_seconds: int = 60
    max_concurrency: int = 1


@dataclass(frozen=True, slots=True)
class Task:
    task_id: str
    owner_id: str
    agent_id: str
    objective: str
    acceptance_criteria: tuple[str, ...]
    resource_ids: tuple[str, ...]
    actions: tuple[str, ...]
    cost_limit: int
    deadline: str
    status: TaskStatus
    version: int


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    task_id: str
    action_id: str
    resource_id: str
    action: str
    idempotency_key: str
    expected_revision: str
    deadline: datetime
    cancellation: threading.Event


@dataclass(frozen=True, slots=True)
class ActionResult:
    action_id: str
    status: str
    result: Any
    verified: bool
    evidence_hash: str


class ExecutionAdapter(Protocol):
    provider: str
    actions: frozenset[str]

    def current_revision(self, resource_id: str) -> str: ...
    def execute(self, context: ExecutionContext, payload: Any) -> Any: ...
    def verify(self, context: ExecutionContext, result: Any) -> bool: ...


def _time(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex


def _bounded_strings(values: object, field: str, maximum: int = 100) -> tuple[str, ...]:
    if not isinstance(values, tuple) or not values or len(values) > maximum:
        raise ValueError(f"{field} must be a non-empty tuple with at most {maximum} items")
    if any(not isinstance(x, str) or not x or len(x) > 300 for x in values):
        raise ValueError(f"{field} contains an invalid value")
    if len(set(values)) != len(values):
        raise ValueError(f"{field} contains duplicates")
    return cast(tuple[str, ...], values)


class OrchestrationStore:
    """Single-host SQLite store for agents, tasks and idempotent action records."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("orchestration store requires file-backed SQLite")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS agents (
              agent_id TEXT PRIMARY KEY, provider TEXT NOT NULL, capabilities TEXT NOT NULL,
              actions TEXT NOT NULL, resource_ids TEXT NOT NULL, max_cost_units INTEGER NOT NULL,
              max_runtime_seconds INTEGER NOT NULL, max_concurrency INTEGER NOT NULL,
              status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
              task_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, agent_id TEXT NOT NULL,
              objective TEXT NOT NULL, acceptance_criteria TEXT NOT NULL,
              resource_ids TEXT NOT NULL, actions TEXT NOT NULL, cost_limit INTEGER NOT NULL,
              deadline TEXT NOT NULL, status TEXT NOT NULL, version INTEGER NOT NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_owner ON tasks(owner_id,created_at);
            CREATE TABLE IF NOT EXISTS action_runs (
              action_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, resource_id TEXT NOT NULL,
              action TEXT NOT NULL, cost_units INTEGER NOT NULL,
              idempotency_key TEXT NOT NULL UNIQUE,
              expected_revision TEXT NOT NULL, status TEXT NOT NULL,
              result_json TEXT, evidence_hash TEXT, created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS resource_locks (
              resource_id TEXT PRIMARY KEY, action_id TEXT NOT NULL UNIQUE,
              acquired_at TEXT NOT NULL
            );
            -- An action abandoned mid-flight leaves provider state unknown. Only an
            -- operator who has independently checked the provider may close it, and only
            -- once: the primary key makes a second resolution impossible.
            CREATE TABLE IF NOT EXISTS operator_resolutions (
              action_id TEXT PRIMARY KEY, outcome TEXT NOT NULL,
              observed_revision TEXT NOT NULL, evidence TEXT NOT NULL,
              operator_id TEXT NOT NULL, resolved_at TEXT NOT NULL
            );
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def register_agent(self, spec: AgentRegistration, now: datetime | None = None) -> None:
        """Insert or update an agent registration.

        Registration deliberately does **not** touch ``status``. Re-registering an agent
        with an updated capability or limit set must not resurrect an agent that an owner
        disabled; only :meth:`set_agent_status` may change lifecycle state.
        """
        _bounded_strings(spec.capabilities, "capabilities")
        _bounded_strings(spec.actions, "actions")
        _bounded_strings(spec.resource_ids, "resource_ids")
        if (
            not spec.agent_id
            or not spec.provider
            or len(spec.agent_id) > 200
            or len(spec.provider) > 100
        ):
            raise ValueError("agent identity and provider are required")
        if not (
            1 <= spec.max_cost_units <= 1_000_000
            and 1 <= spec.max_runtime_seconds <= 86400
            and 1 <= spec.max_concurrency <= 32
        ):
            raise ValueError("agent limits are outside supported bounds")
        stamp = _time(now or datetime.now(UTC))
        with closing(self._connect()) as db:
            db.execute(
                """INSERT INTO agents VALUES(?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(agent_id) DO UPDATE SET provider=excluded.provider,
              capabilities=excluded.capabilities,actions=excluded.actions,
              resource_ids=excluded.resource_ids,max_cost_units=excluded.max_cost_units,
              max_runtime_seconds=excluded.max_runtime_seconds,
              max_concurrency=excluded.max_concurrency,
              updated_at=excluded.updated_at""",
                (
                    spec.agent_id,
                    spec.provider,
                    json.dumps(spec.capabilities),
                    json.dumps(spec.actions),
                    json.dumps(spec.resource_ids),
                    spec.max_cost_units,
                    spec.max_runtime_seconds,
                    spec.max_concurrency,
                    AgentStatus.ACTIVE.value,
                    stamp,
                    stamp,
                ),
            )

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        for key in ("capabilities", "actions", "resource_ids"):
            data[key] = json.loads(data[key])
        return data

    def set_agent_status(
        self, agent_id: str, status: AgentStatus, now: datetime | None = None
    ) -> None:
        with closing(self._connect()) as db:
            changed = db.execute(
                "UPDATE agents SET status=?,updated_at=? WHERE agent_id=?",
                (status.value, _time(now or datetime.now(UTC)), agent_id),
            ).rowcount
        if changed != 1:
            raise KeyError("agent not found")

    def create_task(self, task: Task, now: datetime, max_concurrency: int) -> None:
        stamp = _time(now)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE agent_id=? AND status IN ('queued','running')",
                (task.agent_id,),
            ).fetchone()[0]
            if active >= max_concurrency:
                db.rollback()
                raise TaskConflict("agent concurrency limit reached")
            db.execute(
                """INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    task.task_id,
                    task.owner_id,
                    task.agent_id,
                    task.objective,
                    json.dumps(task.acceptance_criteria),
                    json.dumps(task.resource_ids),
                    json.dumps(task.actions),
                    task.cost_limit,
                    task.deadline,
                    task.status.value,
                    task.version,
                    stamp,
                    stamp,
                ),
            )
            db.commit()

    def get_task(self, task_id: str) -> Task | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return None
        return Task(
            row["task_id"],
            row["owner_id"],
            row["agent_id"],
            row["objective"],
            tuple(json.loads(row["acceptance_criteria"])),
            tuple(json.loads(row["resource_ids"])),
            tuple(json.loads(row["actions"])),
            row["cost_limit"],
            row["deadline"],
            TaskStatus(row["status"]),
            row["version"],
        )

    def transition_task(
        self,
        task_id: str,
        expected_version: int,
        allowed: set[TaskStatus],
        target: TaskStatus,
        now: datetime,
    ) -> Task:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                db.rollback()
                raise KeyError("task not found")
            if row["version"] != expected_version or TaskStatus(row["status"]) not in allowed:
                db.rollback()
                raise TaskConflict("task state or version changed")
            db.execute(
                "UPDATE tasks SET status=?,version=version+1,updated_at=? WHERE task_id=?",
                (target.value, _time(now), task_id),
            )
            db.commit()
        updated = self.get_task(task_id)
        if updated is None:
            # Unreachable while the row is inside the same transaction, but an assert here
            # would silently disappear under `python -O` and return None to a typed caller.
            raise TaskConflict("task vanished after transition")
        return updated

    def reserve_action(
        self,
        *,
        action_id: str,
        task_id: str,
        resource_id: str,
        action: str,
        cost_units: int,
        cost_limit: int,
        idempotency_key: str,
        expected_revision: str,
        now: datetime,
    ) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM action_runs WHERE idempotency_key=?", (idempotency_key,)
            ).fetchone():
                db.rollback()
                raise TaskConflict("idempotency key has already been used")
            spent = db.execute(
                "SELECT COALESCE(SUM(cost_units),0) FROM action_runs"
                " WHERE task_id=? AND status IN"
                " ('running','succeeded','reconciliation_required')",
                (task_id,),
            ).fetchone()[0]
            if isinstance(cost_units, bool) or cost_units < 0 or spent + cost_units > cost_limit:
                db.rollback()
                raise PolicyDenied("task_cost_budget_exceeded")
            if db.execute(
                "SELECT 1 FROM resource_locks WHERE resource_id=?", (resource_id,)
            ).fetchone():
                db.rollback()
                raise TaskConflict("resource already has an active action")
            db.execute(
                "INSERT INTO action_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    action_id,
                    task_id,
                    resource_id,
                    action,
                    cost_units,
                    idempotency_key,
                    expected_revision,
                    "running",
                    None,
                    None,
                    _time(now),
                    _time(now),
                ),
            )
            db.execute(
                "INSERT INTO resource_locks VALUES(?,?,?)", (resource_id, action_id, _time(now))
            )
            db.commit()

    def recoverable_action(self, action_id: str) -> dict[str, Any] | None:
        """Read-only view of an action awaiting operator reconciliation.

        Returns ``None`` when the action does not exist, is not in
        ``reconciliation_required``, or no longer holds the matching resource lock.
        """
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT action_id,task_id,resource_id,status FROM action_runs WHERE action_id=?",
                (action_id,),
            ).fetchone()
            if row is None or row["status"] != "reconciliation_required":
                return None
            lock = db.execute(
                "SELECT resource_id FROM resource_locks WHERE action_id=?", (action_id,)
            ).fetchone()
        if lock is None or lock["resource_id"] != row["resource_id"]:
            return None
        return {
            "action_id": row["action_id"],
            "task_id": row["task_id"],
            "resource_id": row["resource_id"],
            "status": row["status"],
        }

    def resolve_action(
        self,
        *,
        action_id: str,
        outcome: str,
        observed_revision: str,
        evidence: str,
        operator_id: str,
        now: datetime,
    ) -> dict[str, Any]:
        """Record an operator-verified outcome for an abandoned action, in one transaction.

        Validation, the resolution record, the terminal status and the lock release are
        atomic, so two operators cannot both close the same action and a resolution can
        never leave the lock behind.
        """
        if outcome not in {"succeeded", "failed"}:
            raise ValueError("outcome must be succeeded or failed")
        stamp = _time(now)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT task_id,resource_id,status FROM action_runs WHERE action_id=?",
                    (action_id,),
                ).fetchone()
                if row is None or row["status"] != "reconciliation_required":
                    raise TaskConflict("action is not awaiting reconciliation")
                lock = db.execute(
                    "SELECT resource_id FROM resource_locks WHERE action_id=?", (action_id,)
                ).fetchone()
                if lock is None or lock["resource_id"] != row["resource_id"]:
                    raise TaskConflict("expected resource lock is missing or inconsistent")
                db.execute(
                    "INSERT INTO operator_resolutions VALUES(?,?,?,?,?,?)",
                    (action_id, outcome, observed_revision, evidence, operator_id, stamp),
                )
                db.execute(
                    "UPDATE action_runs SET status=?,updated_at=? WHERE action_id=?",
                    (outcome, stamp, action_id),
                )
                db.execute("DELETE FROM resource_locks WHERE action_id=?", (action_id,))
                db.commit()
            except BaseException:
                db.rollback()
                raise
        return {
            "action_id": action_id,
            "task_id": row["task_id"],
            "resource_id": row["resource_id"],
            "outcome": outcome,
            "resolved_at": stamp,
        }

    def finish_action(
        self,
        action_id: str,
        status: str,
        result: Any,
        evidence_hash: str,
        now: datetime,
        release_lock: bool = True,
    ) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                """UPDATE action_runs SET status=?,result_json=?,evidence_hash=?,updated_at=?
              WHERE action_id=? AND status='running'""",
                (
                    status,
                    json.dumps(result, sort_keys=True, default=str),
                    evidence_hash,
                    _time(now),
                    action_id,
                ),
            ).rowcount
            if changed != 1:
                db.rollback()
                raise TaskConflict("action is no longer running")
            if release_lock:
                db.execute("DELETE FROM resource_locks WHERE action_id=?", (action_id,))
            db.commit()


class TaskManager:
    def __init__(
        self,
        store: OrchestrationStore,
        security: SecurityStore,
        authenticator: Authenticator,
        max_task_seconds: int = 300,
    ):
        if not 1 <= max_task_seconds <= 86400:
            raise ValueError("invalid host task limit")
        self.store, self.security, self.authenticator = store, security, authenticator
        self.max_task_seconds = max_task_seconds

    def _principal(self, credential: str) -> Principal:
        if not credential:
            raise AuthenticationError("credentials are required")
        principal_value: object = self.authenticator.authenticate(credential)
        if (
            not isinstance(principal_value, Principal)
            or not principal_value.subject
            or not principal_value.roles
        ):
            raise AuthenticationError("identity provider returned an invalid principal")
        return principal_value

    def register_agent(
        self, credential: str, spec: AgentRegistration, now: datetime | None = None
    ) -> None:
        principal = self._principal(credential)
        if "owner" not in principal.roles:
            raise AuthenticationError("owner role required")
        self.store.register_agent(spec, now)

    def set_agent_status(
        self,
        credential: str,
        agent_id: str,
        status: AgentStatus,
        now: datetime | None = None,
    ) -> None:
        """Owner-only kill switch. Disabling an agent stops all further execution."""
        principal = self._principal(credential)
        if "owner" not in principal.roles:
            raise AuthenticationError("owner role required")
        if not isinstance(status, AgentStatus):
            raise TypeError("status must be an AgentStatus")
        self.store.set_agent_status(agent_id, status, now)

    def create_task(
        self,
        credential: str,
        *,
        agent_id: str,
        objective: str,
        acceptance_criteria: tuple[str, ...],
        resource_ids: tuple[str, ...],
        actions: tuple[str, ...],
        cost_limit: int,
        timeout_seconds: int,
        now: datetime | None = None,
    ) -> Task:
        principal = self._principal(credential)
        if "owner" not in principal.roles:
            raise AuthenticationError("owner role required")
        agent = self.store.get_agent(agent_id)
        if agent is None or agent["status"] != AgentStatus.ACTIVE.value:
            raise PolicyDenied("agent_missing_or_disabled")
        _bounded_strings(acceptance_criteria, "acceptance_criteria")
        _bounded_strings(resource_ids, "resource_ids")
        _bounded_strings(actions, "actions")
        if not objective.strip() or len(objective) > 4000:
            raise ValueError("objective must contain 1 to 4000 characters")
        if not 1 <= timeout_seconds <= min(self.max_task_seconds, agent["max_runtime_seconds"]):
            raise ValueError("task timeout exceeds host or agent limit")
        if isinstance(cost_limit, bool) or not 1 <= cost_limit <= min(
            agent["max_cost_units"], 1_000_000
        ):
            raise ValueError("task cost exceeds agent limit")
        if not set(resource_ids).issubset(agent["resource_ids"]) or not set(actions).issubset(
            agent["actions"]
        ):
            raise PolicyDenied("task scope exceeds agent registration")
        current = now or datetime.now(UTC)
        task = Task(
            _id("task"),
            principal.subject,
            agent_id,
            objective.strip(),
            acceptance_criteria,
            resource_ids,
            actions,
            cost_limit,
            _time(current + timedelta(seconds=timeout_seconds)),
            TaskStatus.QUEUED,
            1,
        )
        self.store.create_task(task, current, agent["max_concurrency"])
        self.security.put_grant(
            task.task_id,
            agent_id,
            {
                "resource_ids": list(resource_ids),
                "actions": list(actions),
                "automatic_actions": [],
                "allowed_data_classes": ["public", "internal", "confidential"],
                "max_cost_units": cost_limit,
            },
            current + timedelta(seconds=timeout_seconds),
            current,
        )
        return task

    def cancel_task(
        self, credential: str, task_id: str, expected_version: int, now: datetime | None = None
    ) -> Task:
        principal = self._principal(credential)
        task = self.store.get_task(task_id)
        if task is None:
            raise KeyError("task not found")
        if "owner" not in principal.roles or task.owner_id != principal.subject:
            raise AuthenticationError("task owner authority required")
        return self.store.transition_task(
            task_id,
            expected_version,
            {TaskStatus.QUEUED, TaskStatus.RUNNING},
            TaskStatus.CANCELLED,
            now or datetime.now(UTC),
        )

    def close_task(
        self,
        credential: str,
        task_id: str,
        expected_version: int,
        succeeded: bool,
        now: datetime | None = None,
    ) -> Task:
        principal = self._principal(credential)
        task = self.store.get_task(task_id)
        if task is None:
            raise KeyError("task not found")
        if "owner" not in principal.roles or task.owner_id != principal.subject:
            raise AuthenticationError("task owner authority required")
        if not isinstance(succeeded, bool):
            raise TypeError("succeeded must be boolean")
        target = TaskStatus.SUCCEEDED if succeeded else TaskStatus.FAILED
        return self.store.transition_task(
            task_id,
            expected_version,
            {TaskStatus.RUNNING, TaskStatus.QUEUED},
            target,
            now or datetime.now(UTC),
        )


class ExecutionService:
    """Execute one approved adapter action with revision, idempotency and verification gates."""

    def __init__(
        self,
        store: OrchestrationStore,
        security: SecurityStore,
        authenticator: Authenticator,
        authorizer: SecureAuthorizer,
        resource_provider: Callable[[str], str],
    ):
        self.store, self.security, self.authenticator, self.authorizer = (
            store,
            security,
            authenticator,
            authorizer,
        )
        if resource_provider is None:
            raise ValueError("trusted resource provider resolver is required")
        self.resource_provider = resource_provider
        self.adapters: dict[str, ExecutionAdapter] = {}

    def register_adapter(self, adapter: ExecutionAdapter) -> None:
        if not adapter.provider or not adapter.actions:
            raise ValueError("adapter provider and actions are required")
        if adapter.provider in self.adapters:
            raise ValueError("adapter provider already registered")
        self.adapters[adapter.provider] = adapter

    def execute(
        self,
        credential: str,
        *,
        task_id: str,
        resource_id: str,
        action: str,
        payload: Any,
        cost_units: int,
        idempotency_key: str,
        expected_revision: str,
        approval: dict[str, str] | None = None,
        now: datetime | None = None,
    ) -> ActionResult:
        principal = self.authenticator.authenticate(credential) if credential else None
        if not isinstance(principal, Principal) or "agent" not in principal.roles:
            raise AuthenticationError("authenticated agent identity required")
        task = self.store.get_task(task_id)
        if task is None or task.status not in {TaskStatus.QUEUED, TaskStatus.RUNNING}:
            raise PolicyDenied("task_not_executable")
        if task.agent_id != principal.subject:
            raise AuthenticationError("agent does not own task")
        current = now or datetime.now(UTC)
        deadline = datetime.fromisoformat(task.deadline)
        if (
            current.tzinfo is None
            or current.utcoffset() is None
            or deadline.tzinfo is None
            or deadline.utcoffset() is None
            or current >= deadline
        ):
            raise PolicyDenied("task_expired")
        # Wall time establishes how much task budget remains; monotonic time enforces
        # it across slow provider calls without being affected by clock adjustments.
        monotonic_deadline = time.monotonic() + (deadline - current).total_seconds()
        if resource_id not in task.resource_ids or action not in task.actions:
            raise PolicyDenied("task_scope_violation")
        agent = self.store.get_agent(task.agent_id)
        if agent is None or agent["status"] != AgentStatus.ACTIVE.value:
            raise PolicyDenied("agent_disabled")
        provider = self.resource_provider(resource_id)
        if not provider:
            raise PolicyDenied("trusted_resource_provider_unknown")
        adapter = self.adapters.get(provider)
        if adapter is None or action not in adapter.actions:
            raise PolicyDenied("adapter_or_action_unavailable")
        if not 8 <= len(idempotency_key) <= 200:
            raise ValueError("idempotency key must contain 8 to 200 characters")
        if not expected_revision:
            raise ValueError("expected source revision is required")
        observed_revision = adapter.current_revision(resource_id)
        if observed_revision != expected_revision:
            raise TaskConflict("resource revision changed; re-plan before execution")
        self.authorizer.authorize(
            authenticated_actor_id=principal.subject,
            task_id=task_id,
            resource_id=resource_id,
            action=action,
            payload=payload,
            cost_units=cost_units,
            approval=approval,
            now=current,
        )
        if time.monotonic() >= monotonic_deadline:
            raise PolicyDenied("task_expired")
        if task.status == TaskStatus.QUEUED:
            self.store.transition_task(
                task_id, task.version, {TaskStatus.QUEUED}, TaskStatus.RUNNING, current
            )
        action_id = _id("action")
        self.store.reserve_action(
            action_id=action_id,
            task_id=task_id,
            resource_id=resource_id,
            action=action,
            cost_units=cost_units,
            cost_limit=task.cost_limit,
            idempotency_key=idempotency_key,
            expected_revision=expected_revision,
            now=current,
        )
        context = ExecutionContext(
            task_id,
            action_id,
            resource_id,
            action,
            idempotency_key,
            expected_revision,
            deadline,
            threading.Event(),
        )
        dispatched = False
        try:
            # Every deadline decision uses the caller-supplied clock so a single
            # execution never mixes injected and wall-clock time.
            if time.monotonic() >= monotonic_deadline:
                raise TimeoutError("task deadline reached")
            # From here on the provider may have observed a request. Only failures past
            # this line leave external state unknown; anything earlier is a clean failure.
            dispatched = True
            result = adapter.execute(context, payload)
            if context.cancellation.is_set() or time.monotonic() >= monotonic_deadline:
                raise TimeoutError("adapter exceeded task deadline or was cancelled")
            if adapter.current_revision(resource_id) == expected_revision:
                raise TaskConflict(
                    "adapter reported success without changing the resource revision"
                )
            if not adapter.verify(context, result):
                raise PolicyDenied("independent_result_verification_failed")
            evidence_hash = "sha256:" + hashlib.sha256(canonical_json(result)).hexdigest()
            self.store.finish_action(action_id, "succeeded", result, evidence_hash, current)
            self.security.append_audit(
                {
                    "actor_id": principal.subject,
                    "task_id": task_id,
                    "resource_id": resource_id,
                    "action": action,
                    "action_id": action_id,
                    "decision": "executed",
                    "outcome": "succeeded",
                    "dispatched": True,
                    "evidence_hash": evidence_hash,
                    "occurred_at": _time(current),
                }
            )
            return ActionResult(action_id, "succeeded", result, True, evidence_hash)
        except Exception as exc:
            digest = "sha256:" + hashlib.sha256(str(exc).encode()).hexdigest()
            # A failure before dispatch changed nothing externally: release the lock and
            # record a plain failure. A failure after dispatch leaves provider state
            # unknown, so the lock is retained and an operator must reconcile it.
            status = "reconciliation_required" if dispatched else "failed"
            try:
                self.store.finish_action(
                    action_id,
                    status,
                    {"error_type": type(exc).__name__, "dispatched": dispatched},
                    digest,
                    current,
                    release_lock=not dispatched,
                )
            finally:
                self.security.append_audit(
                    {
                        "actor_id": principal.subject,
                        "task_id": task_id,
                        "resource_id": resource_id,
                        "action": action,
                        "action_id": action_id,
                        "decision": "executed",
                        "outcome": status,
                        "dispatched": dispatched,
                        "error_type": type(exc).__name__,
                        "occurred_at": _time(current),
                    }
                )
            raise
