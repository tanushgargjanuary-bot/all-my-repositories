import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from odp_core.errors import PolicyDenied
from odp_core.orchestration import (
    AgentRegistration,
    AuthenticationError,
    ExecutionService,
    OrchestrationStore,
    Principal,
    TaskConflict,
    TaskManager,
    TaskStatus,
)
from odp_core.secure_authorizer import SecureAuthorizer
from odp_core.security_store import SecurityStore

NOW = datetime.now(UTC)


class Tokens:
    def __init__(self):
        self.values = {
            "owner-token": Principal("owner-1", frozenset({"owner"})),
            "agent-token": Principal("agent-1", frozenset({"agent"})),
        }

    def authenticate(self, credential):
        return self.values.get(credential)


class Adapter:
    provider = "test"
    actions = frozenset({"write"})

    def __init__(self):
        self.revision = "r1"
        self.calls = 0

    def current_revision(self, resource_id):
        return self.revision

    def execute(self, context, payload):
        self.calls += 1
        self.revision = "r2"
        return {"updated": payload}

    def verify(self, context, result):
        return result == {"updated": {"value": 1}}


class BadAdapter(Adapter):
    def verify(self, context, result):
        return False


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = OrchestrationStore(root / "orchestration.db")
        self.security = SecurityStore(root / "security.db")
        self.security.put_resource("res-1", "public", True)
        # Test fixture records the provider association for the trusted resource.
        with self.security._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS resource_provider(resource_id TEXT PRIMARY KEY,provider TEXT NOT NULL)"
            )
            db.execute("INSERT INTO resource_provider VALUES('res-1','test')")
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
        # Adapter routing is explicit. Test resource metadata supplies provider.
        self.authorizer = SecureAuthorizer(self.security, {"owner": b"k" * 32})
        self.exec = ExecutionService(
            self.store, self.security, self.auth, self.authorizer, lambda rid: "test"
        )
        self.adapter = Adapter()
        self.exec.register_adapter(self.adapter)

    def tearDown(self):
        self.tmp.cleanup()

    def test_requires_authentication_and_owner_role_for_registration(self):
        with self.assertRaises(AuthenticationError):
            self.manager.register_agent(
                "agent-token", AgentRegistration("x", "p", ("c",), ("a",), ("r",))
            )
        with self.assertRaises(AuthenticationError):
            self.manager.create_task(
                "bad",
                agent_id="agent-1",
                objective="x",
                acceptance_criteria=("done",),
                resource_ids=("res-1",),
                actions=("write",),
                cost_limit=1,
                timeout_seconds=10,
            )

    def test_reregistering_an_agent_does_not_reactivate_it(self):
        """Registration is not authorisation, and it is not resurrection either."""
        from odp_core.orchestration import AgentStatus

        self.manager.set_agent_status("owner-token", "agent-1", AgentStatus.DISABLED, now=NOW)
        self.assertEqual(self.store.get_agent("agent-1")["status"], "disabled")
        # Re-registering with the same (or new) limits must leave the kill switch alone.
        self.manager.register_agent(
            "owner-token",
            AgentRegistration("agent-1", "local", ("summarise", "extra"), ("write",), ("res-1",)),
            now=NOW,
        )
        self.assertEqual(self.store.get_agent("agent-1")["status"], "disabled")
        self.assertEqual(self.store.get_agent("agent-1")["capabilities"], ["summarise", "extra"])

    def test_only_an_owner_can_change_agent_lifecycle(self):
        from odp_core.orchestration import AgentStatus

        with self.assertRaises(AuthenticationError):
            self.manager.set_agent_status("agent-token", "agent-1", AgentStatus.DISABLED)
        with self.assertRaises(TypeError):
            self.manager.set_agent_status("owner-token", "agent-1", "disabled")  # type: ignore[arg-type]
        with self.assertRaises(KeyError):
            self.manager.set_agent_status("owner-token", "absent", AgentStatus.DISABLED)
        self.manager.set_agent_status("owner-token", "agent-1", AgentStatus.DISABLED, now=NOW)
        self.manager.set_agent_status("owner-token", "agent-1", AgentStatus.ACTIVE, now=NOW)
        self.assertEqual(self.store.get_agent("agent-1")["status"], "active")

    def test_task_scope_cannot_exceed_agent_scope(self):
        with self.assertRaises(PolicyDenied):
            self.manager.create_task(
                "owner-token",
                agent_id="agent-1",
                objective="x",
                acceptance_criteria=("done",),
                resource_ids=("other",),
                actions=("write",),
                cost_limit=1,
                timeout_seconds=10,
            )

    def test_limits_and_input_validation(self):
        with self.assertRaises(ValueError):
            self.manager.create_task(
                "owner-token",
                agent_id="agent-1",
                objective="x",
                acceptance_criteria=("done",),
                resource_ids=("res-1",),
                actions=("write",),
                cost_limit=99,
                timeout_seconds=10,
            )

    def test_task_transition_uses_optimistic_version(self):
        cancelled = self.manager.cancel_task("owner-token", self.task.task_id, 1, now=NOW)
        self.assertEqual(cancelled.status, TaskStatus.CANCELLED)
        with self.assertRaises(TaskConflict):
            self.manager.cancel_task("owner-token", self.task.task_id, 1, now=NOW)

    def test_execution_denies_missing_approval(self):
        with self.assertRaises(PolicyDenied):
            self.exec.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-001",
                expected_revision="r1",
                now=NOW,
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_execution_uses_approval_policy(self):
        # An action not in the trusted authorizer's automatic allowlist needs an approval.
        with self.assertRaises(PolicyDenied):
            self.exec.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-002",
                expected_revision="r1",
                now=NOW,
            )

    def test_revision_mismatch_blocks_execution(self):
        self.adapter.revision = "r2"
        with self.assertRaises(TaskConflict):
            self.exec.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-003",
                expected_revision="r1",
                now=NOW,
            )

    def test_disabled_agent_blocks_execution(self):
        self.store.set_agent_status(
            "agent-1",
            __import__("odp_core.orchestration", fromlist=["AgentStatus"]).AgentStatus.DISABLED,
        )
        with self.assertRaises(PolicyDenied):
            self.exec.execute(
                "agent-token",
                task_id=self.task.task_id,
                resource_id="res-1",
                action="write",
                payload={"value": 1},
                cost_units=1,
                idempotency_key="idem-key-004",
                expected_revision="r1",
                now=NOW,
            )

    def test_agent_concurrency_limit_is_enforced(self):
        with self.assertRaises(TaskConflict):
            self.manager.create_task(
                "owner-token",
                agent_id="agent-1",
                objective="second task",
                acceptance_criteria=("done",),
                resource_ids=("res-1",),
                actions=("write",),
                cost_limit=1,
                timeout_seconds=10,
                now=NOW,
            )

    def test_owner_can_close_task_with_version_check(self):
        closed = self.manager.close_task("owner-token", self.task.task_id, 1, False, now=NOW)
        self.assertEqual(closed.status, TaskStatus.FAILED)

    def test_memory_database_rejected(self):
        with self.assertRaises(ValueError):
            OrchestrationStore(":memory:")


if __name__ == "__main__":
    unittest.main()
