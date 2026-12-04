import tempfile
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odp_core.portfolio_workflows import (
    PortfolioWorkflowStore, WorkflowError, ScopeDenied, RevisionConflict,
    inspect_repository_tree, build_context_packet, PortfolioWorkflowService, WorkspaceManager,
)

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)


class PortfolioWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioWorkflowStore(Path(self.tmp.name) / "workflows.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def grant(self, agent="agent-1", resource="repo-1", actions=None):
        return self.store.grant_access(
            agent_id=agent, resource_id=resource,
            actions=actions or ("local_analysis", "create_draft", "modify_external"),
            data_classes=("internal",), expires_at=NOW + timedelta(hours=1),
            owner_id="owner-1", now=NOW)

    def task(self):
        self.grant()
        return self.store.create_task(
            owner_id="owner-1", agent_id="agent-1", objective="Improve the repository",
            targets={"repo-1": "base-sha-1"}, acceptance_criteria=("Tests pass",),
            budget=100, deadline=NOW + timedelta(hours=1), now=NOW)

    def test_task_lifecycle_is_owner_scoped_audited_and_versioned(self):
        task_id = self.task()
        queued = self.store.get_task(task_id, "owner-1")
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(queued["targets"], {"repo-1": "base-sha-1"})
        self.assertEqual(len(self.store.list_tasks("owner-1")), 1)
        self.assertEqual(self.store.list_tasks("other-owner"), [])
        with self.assertRaises(WorkflowError):
            self.store.get_task(task_id, "other-owner")

        running = self.store.transition_task(
            task_id, "owner-1", expected_version=1, status="running", now=NOW
        )
        self.assertEqual(running["status"], "running")
        self.assertEqual(running["version"], 2)
        with self.assertRaises(RevisionConflict):
            self.store.transition_task(
                task_id, "owner-1", expected_version=1, status="cancelled", now=NOW
            )
        succeeded = self.store.transition_task(
            task_id, "owner-1", expected_version=2, status="succeeded", now=NOW
        )
        self.assertEqual(succeeded["status"], "succeeded")
        self.assertEqual(succeeded["version"], 3)
        with self.assertRaises(WorkflowError):
            self.store.transition_task(
                task_id, "owner-1", expected_version=3, status="running", now=NOW
            )
        self.assertTrue(self.store.audit_valid())

    def test_complete_scan_history_and_rename_detection(self):
        first = self.store.start_scan("github", "installation:7", NOW)
        self.store.finish_scan(first, items=(("42", "owner/old"),), pages=1,
                               complete=True, now=NOW + timedelta(seconds=1))
        second = self.store.start_scan("github", "installation:7", NOW + timedelta(minutes=1))
        result = self.store.finish_scan(second, items=(("42", "owner/new"),), pages=1,
                                        complete=True, now=NOW + timedelta(minutes=2))
        self.assertEqual(result["renames"], [{"provider_id": "42", "from": "owner/old", "to": "owner/new"}])
        self.assertFalse(result["deletions_inferred"])
        self.assertEqual(self.store.scan_history("github")[0]["status"], "complete")

    def test_partial_scan_never_reconciles_deletions_or_renames(self):
        first = self.store.start_scan("github", "identity", NOW)
        self.store.finish_scan(first, items=(("42", "owner/old"),), pages=1, complete=True, now=NOW)
        second = self.store.start_scan("github", "identity", NOW + timedelta(minutes=1))
        result = self.store.finish_scan(second, items=(), pages=1, complete=False,
                                        warnings=("rate limited",), now=NOW + timedelta(minutes=2))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["renames"], [])
        self.assertFalse(result["deletions_inferred"])

    def test_scan_cannot_be_finalised_twice_or_duplicate_ids(self):
        scan = self.store.start_scan("github", "identity", NOW)
        with self.assertRaises(ValueError):
            self.store.finish_scan(scan, items=(("1", "a/b"), ("1", "a/c")),
                                   pages=1, complete=True, now=NOW)
        self.store.finish_scan(scan, items=(), pages=1, complete=True, now=NOW)
        with self.assertRaises(WorkflowError):
            self.store.finish_scan(scan, items=(), pages=1, complete=True, now=NOW)

    def test_snapshot_is_idempotent_for_same_revision(self):
        one = self.store.store_snapshot(provider="github", native_id="42", full_name="a/b",
            revision="sha1", tree=[], facts={"README.md": "hello"}, observed_at=NOW)
        two = self.store.store_snapshot(provider="github", native_id="42", full_name="a/b",
            revision="sha1", tree=[], facts={"README.md": "hello"}, observed_at=NOW)
        self.assertEqual(one, two)
        self.assertEqual(self.store.latest_snapshot("github", "42")["facts"], {"README.md": "hello"})

    def test_agent_grant_is_resource_action_and_expiry_scoped(self):
        self.grant(actions=("read_source",))
        self.assertTrue(self.store.check_access(agent_id="agent-1", resource_id="repo-1",
            action="read_source", data_class="internal", now=NOW))
        self.assertFalse(self.store.check_access(agent_id="agent-1", resource_id="repo-2",
            action="read_source", data_class="internal", now=NOW))
        self.assertFalse(self.store.check_access(agent_id="agent-1", resource_id="repo-1",
            action="modify_external", data_class="internal", now=NOW))
        self.assertFalse(self.store.check_access(agent_id="agent-1", resource_id="repo-1",
            action="read_source", data_class="internal", now=NOW + timedelta(hours=2)))

    def test_only_grant_owner_can_revoke(self):
        grant_id = self.grant()
        with self.assertRaises(WorkflowError):
            self.store.revoke_access(grant_id, "different-owner", NOW)
        self.assertTrue(self.store.check_access(
            agent_id="agent-1", resource_id="repo-1",
            action="local_analysis", data_class="internal", now=NOW,
        ))
        self.store.revoke_access(grant_id, "owner-1", NOW)
        self.assertFalse(self.store.check_access(
            agent_id="agent-1", resource_id="repo-1",
            action="local_analysis", data_class="internal", now=NOW,
        ))

    def test_revocation_is_audited_and_immediate(self):
        grant_id = self.grant()
        self.assertTrue(self.store.check_access(agent_id="agent-1", resource_id="repo-1",
            action="local_analysis", data_class="internal", now=NOW))
        self.store.revoke_access(grant_id, "owner-1", NOW)
        self.assertFalse(self.store.check_access(agent_id="agent-1", resource_id="repo-1",
            action="local_analysis", data_class="internal", now=NOW))
        self.assertTrue(self.store.audit_valid())

    def test_task_requires_grant_for_every_target(self):
        self.grant()
        with self.assertRaises(ScopeDenied):
            self.store.create_task(owner_id="owner-1", agent_id="agent-1", objective="x",
                targets={"repo-1": "sha1", "repo-2": "sha2"}, acceptance_criteria=("done",),
                budget=1, deadline=NOW + timedelta(hours=1), now=NOW)

    def test_proposal_requires_exact_task_revision_and_grant(self):
        task_id = self.task()
        with self.assertRaises(RevisionConflict):
            self.store.submit_proposal(task_id=task_id, agent_id="agent-1",
                resource_id="repo-1", base_revision="stale", patch={"src/a.py": "pass"}, now=NOW)
        with self.assertRaises(ValueError):
            self.store.submit_proposal(task_id=task_id, agent_id="agent-1",
                resource_id="repo-1", base_revision="base-sha-1",
                patch={"../escape.py": "bad"}, now=NOW)

    def test_approval_binds_digest_and_owner(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(task_id=task_id, agent_id="agent-1",
            resource_id="repo-1", base_revision="base-sha-1",
            patch={"src/a.py": "print('safe')"}, now=NOW)
        with self.assertRaises(ScopeDenied):
            self.store.approve_proposal(proposal_id=proposal_id, owner_id="other",
                                        expected_digest=digest, now=NOW)
        with self.assertRaises(ScopeDenied):
            self.store.approve_proposal(proposal_id=proposal_id, owner_id="owner-1",
                                        expected_digest="sha256:wrong", now=NOW)
        self.store.approve_proposal(proposal_id=proposal_id, owner_id="owner-1",
                                    expected_digest=digest, now=NOW)
        self.assertTrue(self.store.audit_valid())

    def test_apply_requires_fresh_revision_and_grant(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(task_id=task_id, agent_id="agent-1",
            resource_id="repo-1", base_revision="base-sha-1",
            patch={"src/a.py": "pass"}, now=NOW)
        self.store.approve_proposal(proposal_id=proposal_id, owner_id="owner-1",
                                    expected_digest=digest, now=NOW)
        with self.assertRaises(RevisionConflict):
            self.store.apply_proposal(proposal_id=proposal_id,
                current_revision=lambda _: "new-sha", apply=lambda *args: {"ok": True}, now=NOW)
        self.assertEqual(self.store._proposal_status(proposal_id), "conflict")

    def test_apply_callback_failure_requires_reconciliation_not_retry(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(task_id=task_id, agent_id="agent-1",
            resource_id="repo-1", base_revision="base-sha-1",
            patch={"src/a.py": "pass"}, now=NOW)
        self.store.approve_proposal(proposal_id=proposal_id, owner_id="owner-1",
                                    expected_digest=digest, now=NOW)
        with self.assertRaises(WorkflowError):
            self.store.apply_proposal(proposal_id=proposal_id,
                current_revision=lambda _: "base-sha-1",
                apply=lambda *args: (_ for _ in ()).throw(TimeoutError()), now=NOW)
        self.assertEqual(self.store._proposal_status(proposal_id), "reconciliation_required")


    def test_authenticated_service_rejects_role_spoofing(self):
        principals = {
            "owner-token": SimpleNamespace(subject="owner-1", roles=frozenset({"owner"})),
            "agent-token": SimpleNamespace(subject="agent-1", roles=frozenset({"agent"})),
        }
        service = PortfolioWorkflowService(self.store, lambda token: principals.get(token))
        with self.assertRaises(ScopeDenied):
            service.grant_access("agent-token", agent_id="agent-1", resource_id="repo-1",
                actions=("read_source",), data_classes=("internal",),
                expires_at=NOW + timedelta(hours=1))
        with self.assertRaises(ScopeDenied):
            service.submit_proposal("agent-token", task_id="task-x", agent_id="other-agent",
                resource_id="repo-1", base_revision="sha", patch={"a.py": "pass"})

    def test_authenticated_owner_can_approve_and_apply_once(self):
        principals = {
            "owner-token": SimpleNamespace(subject="owner-1", roles=frozenset({"owner"})),
            "agent-token": SimpleNamespace(subject="agent-1", roles=frozenset({"agent"})),
        }
        service = PortfolioWorkflowService(self.store, lambda token: principals.get(token))
        service.grant_access("owner-token", agent_id="agent-1", resource_id="repo-1",
            actions=("local_analysis", "create_draft", "modify_external"),
            data_classes=("internal",), expires_at=NOW + timedelta(hours=1), now=NOW)
        task_id = service.create_task("owner-token", agent_id="agent-1",
            objective="change one file", targets={"repo-1": "base-sha-1"},
            acceptance_criteria=("change is verified",), budget=10,
            deadline=NOW + timedelta(minutes=30), now=NOW)
        proposal_id, digest = service.submit_proposal("agent-token", task_id=task_id,
            agent_id="agent-1", resource_id="repo-1", base_revision="base-sha-1",
            patch={"src/a.py": "pass"}, now=NOW)
        service.approve_proposal("owner-token", proposal_id=proposal_id,
                                 expected_digest=digest, now=NOW)
        result = service.apply_proposal("owner-token", proposal_id=proposal_id,
            current_revision=lambda _: "base-sha-1",
            apply=lambda resource, revision, patch: {"new_revision": "new-sha"},
            now=NOW)
        self.assertEqual(result["status"], "applied")
        with self.assertRaises(ScopeDenied):
            service.apply_proposal("owner-token", proposal_id=proposal_id,
                current_revision=lambda _: "new-sha",
                apply=lambda *args: {"new_revision": "another"}, now=NOW)


    def test_workspace_materialises_proposal_without_running_it(self):
        manager = WorkspaceManager(Path(self.tmp.name) / "workspaces")
        workspace = manager.materialise("task-1", "proposal-1",
                                        {"src/module.py": "value = 1\n"})
        target = workspace / "src" / "module.py"
        self.assertEqual(target.read_text(encoding="utf-8"), "value = 1\n")
        with self.assertRaises(ValueError):
            manager.materialise("../escape", "proposal-1", {"file.txt": "bad"})

    def test_repository_inspection_is_bounded_and_does_not_execute(self):
        tree = [
            {"path": "README.md", "type": "blob", "mode": "100644", "size": 5, "sha": "a"},
            {"path": "pyproject.toml", "type": "blob", "mode": "100644", "size": 3, "sha": "b"},
            {"path": "link", "type": "blob", "mode": "120000", "size": 20, "sha": "c"},
            {"path": "../escape", "type": "blob", "mode": "100644", "size": 2, "sha": "d"},
        ]
        calls = []
        result = inspect_repository_tree(tree, lambda p: calls.append(p) or "data",
                                          revision="abc123")
        self.assertEqual(set(calls), {"README.md", "pyproject.toml"})
        self.assertFalse(result["execution_performed"])
        self.assertEqual(result["source_revision"], "abc123")

    def test_repository_inspection_derives_read_only_project_and_ci_signals(self):
        contents = {
            "README.md": "# Demo",
            "pyproject.toml": "[build-system]\\nrequires = []\\n",
            "package.json": '{"scripts":{"test:unit":"vitest run","build":"vite build"}}',
            "package-lock.json": "{}",
            ".github/workflows/ci.yml": "name: CI\\njobs:\\n  test:\\n    steps:\\n      - name: Unit tests\\n        run: python -m unittest discover -s tests -v\\n",
        }
        tree = [
            {"path": path, "type": "blob", "mode": "100644",
             "size": len(value.encode("utf-8")), "sha": str(index)}
            for index, (path, value) in enumerate(contents.items())
        ] + [
            {"path": "src/app.py", "type": "blob", "mode": "100644", "size": 10, "sha": "py"},
            {"path": "src/app.ts", "type": "blob", "mode": "100644", "size": 10, "sha": "ts"},
            {"path": "tests/test_app.py", "type": "blob", "mode": "100644", "size": 10, "sha": "test"},
        ]
        result = inspect_repository_tree(
            tree, lambda path: contents[path], revision="a" * 40
        )
        signals = result["project_signals"]
        self.assertEqual(signals["languages"], ["Python", "TypeScript"])
        self.assertIn("tests/test_app.py", signals["test_paths"])
        self.assertEqual(signals["ci_workflows"], [".github/workflows/ci.yml"])
        self.assertIn("python -m unittest discover -s tests -v", signals["test_commands"])
        self.assertIn("npm run test:unit", signals["test_commands"])
        self.assertIn("npm ci", [item["command"] for item in signals["setup_hints"]])
        self.assertFalse(signals["execution_performed"])

    def test_context_packet_has_revision_evidence_and_no_authority(self):
        snapshot = inspect_repository_tree(
            [{"path": "README.md", "type": "blob", "mode": "100644", "size": 5, "sha": "a"}],
            lambda _: "hello", revision="abc123")
        packet = build_context_packet(repository="owner/repo", revision="abc123", snapshot=snapshot)
        self.assertEqual(packet["source_revision"], "abc123")
        self.assertEqual(packet["schema_version"], 2)
        self.assertEqual(packet["evidence"][0]["blob_sha"], "a")
        self.assertFalse(packet["verification"]["repository_code_executed"])
        self.assertFalse(packet["verification"]["live_ci_status_queried"])
        self.assertEqual(packet["verification"]["commands_executed"], [])
        self.assertIn("no resource access", packet["permissions"])


if __name__ == "__main__":
    unittest.main()
