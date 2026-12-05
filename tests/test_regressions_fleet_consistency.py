"""Regression tests for defects found during the engineering audit.

Each test names the failure it prevents so the reason survives refactoring.
"""

import pathlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from odp_core.fleet_ops import LeaseManager
from odp_core.operations import OperationsError, consistency_check
from odp_core.orchestration import (AgentRegistration, AgentStatus, AuthenticationError,
                                    OrchestrationStore, Principal, TaskConflict, TaskManager,
                                    TaskStatus)
from odp_core.project_intelligence import ProjectIntelligenceStore
from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry
from odp_core.security_store import SecurityStore
from odp_core.state_machine import IllegalTransition

BASE = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
PLUS14 = timezone(timedelta(hours=14))


class LeaseClockIsolationTests(unittest.TestCase):
    """A lease held by one agent must not be stealable via a non-UTC clock."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.leases = LeaseManager(pathlib.Path(self.tmp.name) / "fleet.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_lease_cannot_be_stolen_from_a_different_utc_offset(self):
        self.leases.acquire_lease("res-1", "agent-A", ttl_seconds=60, now=BASE)
        # 30 seconds later the lease is still live, but the caller renders its
        # clock in +14:00. Text comparison used to free the lease early.
        before_expiry = BASE + timedelta(seconds=30)
        result = self.leases.acquire_lease("res-1", "agent-B", ttl_seconds=60,
                                           now=before_expiry.astimezone(PLUS14))
        self.assertFalse(result["acquired"])
        self.assertEqual(result["held_by"], "agent-A")
        self.assertEqual([l["holder"] for l in self.leases.list_active_leases(now=before_expiry)],
                         ["agent-A"])

    def test_expiry_is_evaluated_on_absolute_time(self):
        # Expiry must still fire even when the observer uses a different offset.
        self.leases.acquire_lease("res-1", "agent-A", ttl_seconds=60, now=BASE)
        after_expiry = BASE + timedelta(seconds=61)
        self.assertEqual(self.leases.list_active_leases(now=after_expiry.astimezone(PLUS14)), [])

    def test_stored_timestamps_are_normalised_to_utc(self):
        acquired = self.leases.acquire_lease("res-1", "agent-A", ttl_seconds=60,
                                             now=BASE.astimezone(PLUS14))
        self.assertTrue(acquired["expires_at"].endswith("+00:00"))

    def test_naive_clock_is_rejected(self):
        with self.assertRaises(ValueError):
            self.leases.acquire_lease("res-1", "agent-A", ttl_seconds=60,
                                      now=datetime(2026, 1, 1, 12, 0, 0))

    def test_non_integer_ttl_is_rejected(self):
        with self.assertRaises(ValueError):
            self.leases.acquire_lease("res-1", "agent-A", ttl_seconds=True)  # type: ignore[arg-type]


class ConsistencyAgainstRealStoresTests(unittest.TestCase):
    """``odp consistency`` must run against the actual store schemas."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.registry = ProviderRegistry(self.root / "registry.sqlite3")
        self.security = SecurityStore(self.root / "security.sqlite3")
        self.orchestration = OrchestrationStore(self.root / "orchestration.sqlite3")
        self.intelligence = ProjectIntelligenceStore(self.root / "intelligence.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, **overrides):
        paths = {
            "security_db": self.root / "security.sqlite3",
            "registry_db": self.root / "registry.sqlite3",
            "orchestration_db": self.root / "orchestration.sqlite3",
            "intelligence_db": self.root / "intelligence.sqlite3",
        }
        paths.update(overrides)
        return consistency_check(**paths)

    def test_clean_real_stores_are_healthy(self):
        report = self._run()
        self.assertTrue(report["healthy"], report["findings"])
        self.assertEqual(report["findings"], [])

    def test_registry_resource_missing_security_record_is_reported(self):
        observation = ResourceObservation(
            provider="github", provider_resource_id="1", resource_type="repository",
            display_name="owner/demo", classification="internal",
            source_uri="https://github.com/owner/demo", observed_at=BASE,
        )
        self.registry.record(observation)
        report = self._run()
        self.assertFalse(report["healthy"])
        self.assertIn("resource_missing_security_record",
                      {finding["kind"] for finding in report["findings"]})

    def test_swapped_registry_flag_gives_an_actionable_error(self):
        # Pointing --registry-db at the security store used to crash with a raw
        # sqlite3 error instead of a clear ODPError.
        with self.assertRaisesRegex(OperationsError, "registry database is missing expected tables"):
            self._run(registry_db=self.root / "security.sqlite3")


class _Auth:
    def authenticate(self, credential):
        table = {
            "owner-token": Principal("owner-1", frozenset({"owner"})),
            "agent-token": Principal("agent-1", frozenset({"agent"})),
        }
        if credential not in table:
            raise AuthenticationError("unknown credential")
        return table[credential]


class TaskLifecycleGraphTests(unittest.TestCase):
    """Terminal tasks must not be revivable through the orchestration store."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.store = OrchestrationStore(root / "orchestration.sqlite3")
        self.security = SecurityStore(root / "security.sqlite3")
        self.manager = TaskManager(self.store, self.security, _Auth())
        self.manager.register_agent("owner-token", AgentRegistration(
            "agent-1", "test", ("analyse",), ("read_metadata",), ("res-1",),
            max_cost_units=10, max_runtime_seconds=60, max_concurrency=2), now=BASE)
        self.task = self.manager.create_task(
            "owner-token", agent_id="agent-1", objective="read",
            acceptance_criteria=("done",), resource_ids=("res-1",),
            actions=("read_metadata",), cost_limit=5, timeout_seconds=30, now=BASE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cancelled_task_cannot_be_closed_or_revived(self):
        cancelled = self.manager.cancel_task("owner-token", self.task.task_id, 1, now=BASE)
        self.assertEqual(cancelled.status, TaskStatus.CANCELLED)
        # close_task only accepts RUNNING/QUEUED, so a cancelled task is rejected
        # as a scope conflict. Revival is additionally blocked at the store layer.
        with self.assertRaises(TaskConflict):
            self.manager.close_task("owner-token", self.task.task_id, cancelled.version,
                                    succeeded=True, now=BASE)
        with self.assertRaises(IllegalTransition):
            self.store.transition_task(self.task.task_id, cancelled.version,
                                       {TaskStatus.CANCELLED}, TaskStatus.RUNNING, BASE)

    def test_stale_version_still_reports_conflict_not_lifecycle_error(self):
        self.manager.cancel_task("owner-token", self.task.task_id, 1, now=BASE)
        with self.assertRaises(TaskConflict):
            self.manager.cancel_task("owner-token", self.task.task_id, 1, now=BASE)

    def test_disabled_agent_is_not_treated_as_authorised(self):
        self.store.set_agent_status("agent-1", AgentStatus.DISABLED)
        from odp_core.errors import PolicyDenied
        with self.assertRaises(PolicyDenied):
            self.manager.create_task(
                "owner-token", agent_id="agent-1", objective="x",
                acceptance_criteria=("done",), resource_ids=("res-1",),
                actions=("read_metadata",), cost_limit=1, timeout_seconds=10, now=BASE)


if __name__ == "__main__":
    unittest.main()
