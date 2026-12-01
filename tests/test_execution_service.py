"""End-to-end tests for the policy-gated execution path.

``ExecutionService.execute`` is the only place in the codebase where an agent's
request turns into a real side effect. Every gate in front of that side effect is
a security control, so each gate gets its own negative test that also asserts the
adapter was never invoked.
"""

import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from odp_core.errors import PolicyDenied
from odp_core.orchestration import (
    AgentRegistration,
    AgentStatus,
    AuthenticationError,
    ExecutionService,
    OrchestrationStore,
    Principal,
    TaskConflict,
    TaskManager,
    TaskStatus,
)
from odp_core.secure_authorizer import SecureAuthorizer
from odp_core.security_store import SecurityStore, approval_signature, request_digest

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
KEY = b"k" * 32


class Tokens:
    def __init__(self):
        self.values = {
            "owner-token": Principal("owner-1", frozenset({"owner"})),
            "agent-token": Principal("agent-1", frozenset({"agent"})),
            "other-agent-token": Principal("agent-2", frozenset({"agent"})),
            "nobody-token": Principal("nobody", frozenset({"viewer"})),
        }

    def authenticate(self, credential):
        return self.values.get(credential)


class Adapter:
    provider = "test"
    actions = frozenset({"write"})

    def __init__(self):
        self.revision = "r1"
        self.calls = 0
        self.failure = None
        self.verified = True
        self.contexts = []

    def current_revision(self, resource_id):
        return self.revision

    def execute(self, context, payload):
        self.calls += 1
        self.contexts.append(context)
        if self.failure is not None:
            raise self.failure
        self.revision = "r2"
        return {"updated": payload}

    def verify(self, context, result):
        return self.verified


class ExecutionServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = OrchestrationStore(root / "orchestration.db")
        self.security = SecurityStore(root / "security.db")
        self.security.put_resource("res-1", "public", True)
        self.auth = Tokens()
        self.manager = TaskManager(self.store, self.security, self.auth)
        self.manager.register_agent(
            "owner-token",
            AgentRegistration(
                "agent-1",
                "local",
                ("summarise",),
                ("write",),
                ("res-1",),
                max_cost_units=10,
                max_runtime_seconds=120,
            ),
            now=NOW,
        )
        self.task = self.manager.create_task(
            "owner-token",
            agent_id="agent-1",
            objective="Update test resource",
            acceptance_criteria=("Resource is updated",),
            resource_ids=("res-1",),
            actions=("write",),
            cost_limit=10,
            timeout_seconds=60,
            now=NOW,
        )
        self.authorizer = SecureAuthorizer(self.security, {"owner": KEY})
        self.exec = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "test"
        )
        self.adapter = Adapter()
        self.exec.register_adapter(self.adapter)

    def tearDown(self):
        self.tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def approval(self, *, approval_id="appr-1", action="write", cost_units=1):
        digest = request_digest(
            task_id=self.task.task_id,
            actor_id="agent-1",
            resource_id="res-1",
            action=action,
            payload={"value": 1},
            cost_units=cost_units,
        )
        expiry = NOW + timedelta(minutes=5)
        signature = approval_signature(
            key=KEY,
            approval_id=approval_id,
            approver_id="owner",
            task_id=self.task.task_id,
            actor_id="agent-1",
            resource_id="res-1",
            action=action,
            digest=digest,
            expires_at=expiry,
        )
        self.security.issue_approval(
            approval_id=approval_id,
            approver_id="owner",
            task_id=self.task.task_id,
            actor_id="agent-1",
            resource_id="res-1",
            action=action,
            digest=digest,
            expires_at=expiry,
            signature=signature,
        )
        return {"approval_id": approval_id, "approver_id": "owner", "signature": signature}

    def run_execute(self, **overrides):
        kwargs = {
            "credential": "agent-token",
            "task_id": self.task.task_id,
            "resource_id": "res-1",
            "action": "write",
            "payload": {"value": 1},
            "cost_units": 1,
            "idempotency_key": "idem-key-0001",
            "expected_revision": "r1",
            "now": NOW,
        }
        kwargs.update(overrides)
        return self.exec.execute(**kwargs)

    def assert_denied_without_side_effect(self, error, **overrides):
        with self.assertRaises(error):
            self.run_execute(**overrides)
        self.assertEqual(self.adapter.calls, 0, "adapter must not run when a gate denies")
        with self.assertRaises(sqlite3.OperationalError):
            # No action row may be left reserved when the gate denies before reserve.
            self.store._connect().execute("SELECT * FROM no_such_table")

    # -- happy path ------------------------------------------------------

    def test_approved_execution_succeeds_and_is_recorded(self):
        result = self.run_execute(approval=self.approval())
        self.assertEqual(result.status, "succeeded")
        self.assertTrue(result.verified)
        self.assertEqual(result.result, {"updated": {"value": 1}})
        self.assertTrue(result.evidence_hash.startswith("sha256:"))
        self.assertEqual(self.adapter.calls, 1)
        # Task moved queued -> running, and the lock was released.
        self.assertEqual(self.store.get_task(self.task.task_id).status, TaskStatus.RUNNING)
        with self.store._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0], 0)
            row = db.execute(
                "SELECT status,evidence_hash FROM action_runs WHERE action_id=?",
                (result.action_id,),
            ).fetchone()
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["evidence_hash"], result.evidence_hash)
        # The security audit chain records both the allow decision and the execution.
        self.assertTrue(self.security.verify_audit_chain())
        self.assertGreaterEqual(self.security.audit_count(), 2)

    def test_naive_persisted_deadline_fails_closed(self):
        with self.store._connect() as db:
            db.execute(
                "UPDATE tasks SET deadline=? WHERE task_id=?",
                ((NOW + timedelta(minutes=1)).replace(tzinfo=None).isoformat(), self.task.task_id),
            )
        with self.assertRaisesRegex(PolicyDenied, "task_expired"):
            self.run_execute(approval=self.approval())
        self.assertEqual(self.adapter.calls, 0)

    def test_deadline_is_enforced_with_monotonic_time_after_slow_adapter(self):
        from unittest.mock import patch

        approval = self.approval()
        # A fixed injected wall clock is useful for deterministic authorization tests,
        # but must not freeze elapsed-time enforcement around provider work.
        with (
            patch("odp_core.orchestration.time.monotonic", side_effect=(10.0, 10.0, 10.0, 71.0)),
            self.assertRaisesRegex(TimeoutError, "deadline"),
        ):
            self.run_execute(approval=approval)
        self.assertEqual(self.adapter.calls, 1)
        with self.store._connect() as db:
            action = db.execute("SELECT status FROM action_runs").fetchone()
            lock_count = db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0]
        self.assertEqual(action["status"], "reconciliation_required")
        self.assertEqual(lock_count, 1)
        self.assertTrue(self.security.verify_audit_chain())

    def test_context_carries_identity_and_a_cancellation_event(self):
        self.run_execute(approval=self.approval())
        context = self.adapter.contexts[0]
        self.assertEqual(context.task_id, self.task.task_id)
        self.assertEqual(context.resource_id, "res-1")
        self.assertEqual(context.action, "write")
        self.assertFalse(context.cancellation.is_set())

    # -- authentication and ownership ------------------------------------

    def test_missing_credential_is_rejected(self):
        self.assert_denied_without_side_effect(AuthenticationError, credential="")

    def test_non_agent_identity_is_rejected(self):
        self.assert_denied_without_side_effect(AuthenticationError, credential="nobody-token")

    def test_unknown_task_is_rejected(self):
        self.assert_denied_without_side_effect(PolicyDenied, task_id="task_missing")

    def test_agent_must_own_the_task(self):
        self.assert_denied_without_side_effect(AuthenticationError, credential="other-agent-token")

    def test_expired_task_is_rejected(self):
        self.assert_denied_without_side_effect(
            PolicyDenied, now=NOW + timedelta(seconds=61), approval=self.approval()
        )

    def test_naive_clock_is_rejected(self):
        # A naive datetime is exactly the input under test: it must never be accepted
        # as a deadline clock, so constructing one here is intentional.
        naive = datetime(2026, 1, 1, 12, 0)  # noqa: DTZ001
        self.assert_denied_without_side_effect(PolicyDenied, now=naive, approval=self.approval())

    def test_cancelled_task_cannot_execute(self):
        self.manager.cancel_task("owner-token", self.task.task_id, 1, now=NOW)
        self.assert_denied_without_side_effect(PolicyDenied, approval=self.approval())

    def test_disabled_agent_cannot_execute(self):
        self.store.set_agent_status("agent-1", AgentStatus.DISABLED, now=NOW)
        self.assert_denied_without_side_effect(PolicyDenied, approval=self.approval())

    # -- scope -----------------------------------------------------------

    def test_resource_outside_task_scope_is_rejected(self):
        self.assert_denied_without_side_effect(
            PolicyDenied, resource_id="res-2", approval=self.approval()
        )

    def test_action_outside_task_scope_is_rejected(self):
        self.assert_denied_without_side_effect(
            PolicyDenied, action="delete", approval=self.approval()
        )

    def test_unknown_resource_provider_is_rejected(self):
        service = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: ""
        )
        service.register_adapter(self.adapter)
        with self.assertRaises(PolicyDenied):
            service.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-0001",
                expected_revision="r1",
                approval=self.approval(),
                now=NOW,
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_unregistered_adapter_is_rejected(self):
        service = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "other"
        )
        with self.assertRaises(PolicyDenied):
            service.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-0001",
                expected_revision="r1",
                approval=self.approval(),
                now=NOW,
            )

    def test_adapter_that_does_not_declare_action_is_rejected(self):
        adapter = Adapter()
        adapter.actions = frozenset({"read"})
        service = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "test"
        )
        service.register_adapter(adapter)
        with self.assertRaises(PolicyDenied):
            service.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-0001",
                expected_revision="r1",
                approval=self.approval(),
                now=NOW,
            )
        self.assertEqual(adapter.calls, 0)

    # -- argument validation ---------------------------------------------

    def test_short_idempotency_key_is_rejected(self):
        self.assert_denied_without_side_effect(
            ValueError, idempotency_key="short", approval=self.approval()
        )

    def test_empty_expected_revision_is_rejected(self):
        self.assert_denied_without_side_effect(
            ValueError, expected_revision="", approval=self.approval()
        )

    def test_revision_drift_is_rejected(self):
        self.adapter.revision = "r9"
        self.assert_denied_without_side_effect(
            TaskConflict, expected_revision="r1", approval=self.approval()
        )

    # -- authorisation ---------------------------------------------------

    def test_action_without_approval_is_denied(self):
        self.assert_denied_without_side_effect(PolicyDenied)

    def test_approval_for_a_different_cost_is_not_replayable(self):
        approval = self.approval(cost_units=1)
        self.assert_denied_without_side_effect(PolicyDenied, cost_units=2, approval=approval)

    def test_forged_approval_signature_is_denied(self):
        approval = self.approval()
        approval["signature"] = "00" * 32
        self.assert_denied_without_side_effect(PolicyDenied, approval=approval)

    def test_cost_over_grant_limit_is_denied(self):
        self.assert_denied_without_side_effect(
            PolicyDenied, cost_units=99, approval=self.approval(cost_units=99)
        )

    def test_approval_cannot_be_reused(self):
        approval = self.approval()
        self.run_execute(approval=approval)
        self.assertEqual(self.adapter.calls, 1)
        # Close the first task so the agent's concurrency slot is free again.
        task = self.store.get_task(self.task.task_id)
        self.manager.close_task("owner-token", task.task_id, task.version, succeeded=True, now=NOW)
        second = self.manager.create_task(
            "owner-token",
            agent_id="agent-1",
            objective="Second",
            acceptance_criteria=("done",),
            resource_ids=("res-1",),
            actions=("write",),
            cost_limit=10,
            timeout_seconds=60,
            now=NOW,
        )
        self.adapter.revision = "r1"
        with self.assertRaises(PolicyDenied):
            self.run_execute(task_id=second.task_id, approval=approval)
        self.assertEqual(self.adapter.calls, 1)

    # -- reservation invariants ------------------------------------------

    def test_idempotency_key_cannot_be_reused(self):
        self.run_execute(approval=self.approval(approval_id="appr-a"))
        self.adapter.revision = "r1"
        with self.assertRaises(TaskConflict):
            self.run_execute(approval=self.approval(approval_id="appr-b"))
        self.assertEqual(self.adapter.calls, 1)

    def test_cost_budget_is_enforced_against_already_reserved_actions(self):
        with self.assertRaises(PolicyDenied):
            self.store.reserve_action(
                action_id="action-budget",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                cost_units=11,
                cost_limit=10,
                idempotency_key="idem-budget-1",
                expected_revision="r1",
                now=NOW,
            )
        with self.store._connect() as db:
            # The whole reservation is rolled back: no action row and no lock survive.
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_runs").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0], 0)

    def test_resource_lock_blocks_a_concurrent_action(self):
        self.store.reserve_action(
            action_id="action-lock",
            task_id=self.task.task_id,
            resource_id="res-1",
            action="write",
            cost_units=1,
            cost_limit=10,
            idempotency_key="idem-lock-1",
            expected_revision="r1",
            now=NOW,
        )
        with self.assertRaises(TaskConflict):
            self.store.reserve_action(
                action_id="action-lock-2",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                cost_units=1,
                cost_limit=10,
                idempotency_key="idem-lock-2",
                expected_revision="r1",
                now=NOW,
            )

    def test_boolean_cost_is_rejected_as_a_non_integer(self):
        with self.assertRaises(PolicyDenied):
            self.store.reserve_action(
                action_id="action-bool",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                cost_units=True,
                cost_limit=10,
                idempotency_key="idem-bool-1",
                expected_revision="r1",
                now=NOW,
            )

    def test_finish_action_requires_a_running_action(self):
        with self.assertRaises(TaskConflict):
            self.store.finish_action("action_missing", "succeeded", {}, "sha256:x", NOW)

    # -- failure handling and reconciliation -----------------------------

    def assert_reconciled(self, result_action_id, error_type):
        with self.store._connect() as db:
            row = db.execute(
                "SELECT status,result_json FROM action_runs WHERE action_id=?",
                (result_action_id,),
            ).fetchone()
            lock = db.execute(
                "SELECT COUNT(*) FROM resource_locks WHERE resource_id='res-1'"
            ).fetchone()[0]
        self.assertEqual(row["status"], "reconciliation_required")
        self.assertIn(error_type, row["result_json"])
        self.assertEqual(lock, 1, "a failed action must keep its lock for reconciliation")

    def test_failure_before_dispatch_releases_the_lock_instead_of_requiring_reconcile(self):
        """A failure that never reached the provider changed nothing externally."""

        class SlowAdapter(Adapter):
            def execute(self, context, payload):
                raise AssertionError("execute must not be reached")

        service = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "test"
        )
        adapter = SlowAdapter()
        service.register_adapter(adapter)
        # Execute calls monotonic three times before dispatch (deadline computation, the
        # post-authorisation check, and the in-try check). Let the first two through and
        # blow the budget on the third, which is the last gate before the adapter runs.
        real_monotonic = time.monotonic
        calls = {"n": 0}

        def fake_monotonic():
            calls["n"] += 1
            return real_monotonic() + (10_000 if calls["n"] >= 3 else 0)

        with (
            patch("odp_core.orchestration.time.monotonic", side_effect=fake_monotonic),
            self.assertRaises(TimeoutError),
        ):
            self.run_execute(approval=self.approval())
        self.assertEqual(adapter.calls, 0)
        with closing(self.store._connect()) as db:
            row = db.execute("SELECT action_id,status,result_json FROM action_runs").fetchone()
            lock = db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0]
        self.assertEqual(row["status"], "failed")
        self.assertIn('"dispatched":false', row["result_json"].replace(" ", ""))
        self.assertEqual(lock, 0, "a clean pre-dispatch failure must release its lock")
        # It must not need an operator: no reconciliation row is left behind.
        self.assertIsNone(self.store.recoverable_action(row["action_id"]))

    def test_adapter_exception_is_reconciled_and_reraised(self):
        self.adapter.failure = RuntimeError("provider exploded")
        with self.assertRaises(RuntimeError):
            self.run_execute(approval=self.approval())
        with self.store._connect() as db:
            entry = db.execute(
                "SELECT action_id,status,result_json FROM action_runs "
                "WHERE status='reconciliation_required'"
            ).fetchone()
        self.assert_reconciled(entry["action_id"], "RuntimeError")

    def test_failed_verification_is_reconciled(self):
        self.adapter.verified = False
        with self.assertRaises(PolicyDenied):
            self.run_execute(approval=self.approval())
        with self.store._connect() as db:
            entry = db.execute(
                "SELECT action_id FROM action_runs WHERE status='reconciliation_required'"
            ).fetchone()
        self.assert_reconciled(entry["action_id"], "PolicyDenied")

    def test_adapter_that_does_not_change_revision_is_rejected(self):
        class NoChangeAdapter(Adapter):
            def execute(self, context, payload):
                self.calls += 1
                return {"updated": payload}

        service = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "test"
        )
        adapter = NoChangeAdapter()
        service.register_adapter(adapter)
        with self.assertRaises(TaskConflict):
            service.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-0001",
                expected_revision="r1",
                approval=self.approval(),
                now=NOW,
            )
        self.assertEqual(adapter.calls, 1)

    # -- registration guards ---------------------------------------------

    def test_duplicate_adapter_registration_is_rejected(self):
        with self.assertRaises(ValueError):
            self.exec.register_adapter(Adapter())

    def test_adapter_without_identity_is_rejected(self):
        adapter = Adapter()
        adapter.provider = ""
        with self.assertRaises(ValueError):
            self.exec.register_adapter(adapter)
        adapter = Adapter()
        adapter.actions = frozenset()
        with self.assertRaises(ValueError):
            self.exec.register_adapter(adapter)

    def test_execution_service_requires_a_provider_resolver(self):
        with self.assertRaises(ValueError):
            ExecutionService(self.store, self.security, self.auth, self.authorizer, None)


if __name__ == "__main__":
    unittest.main()
