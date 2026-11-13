import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from odp_core.portfolio_workflows import (
    PortfolioWorkflowService,
    PortfolioWorkflowStore,
    RevisionConflict,
    ScopeDenied,
    WorkflowError,
    WorkspaceManager,
    build_context_packet,
    inspect_repository_tree,
)

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)


class PortfolioWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioWorkflowStore(Path(self.tmp.name) / "workflows.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def grant(self, agent="agent-1", resource="repo-1", actions=None):
        return self.store.grant_access(
            agent_id=agent,
            resource_id=resource,
            actions=actions or ("local_analysis", "create_draft", "modify_external"),
            data_classes=("internal",),
            expires_at=NOW + timedelta(hours=1),
            owner_id="owner-1",
            now=NOW,
        )

    def task(self):
        self.grant()
        return self.store.create_task(
            owner_id="owner-1",
            agent_id="agent-1",
            objective="Improve the repository",
            targets={"repo-1": "base-sha-1"},
            acceptance_criteria=("Tests pass",),
            budget=100,
            deadline=NOW + timedelta(hours=1),
            now=NOW,
        )

    def test_scan_history_validation_and_freshness_states(self):
        with self.assertRaises(ValueError):
            self.store.start_scan("", "identity", NOW)
        with self.assertRaises(ValueError):
            self.store.latest_scan("github", "")
        with self.assertRaises(ValueError):
            self.store.scan_history("github", 0)
        running = self.store.start_scan("github", "identity", NOW)
        self.assertEqual(self.store.latest_scan("github", "identity", NOW)["freshness"], "running")
        for bad_pages in (True, -1, "1"):
            with self.subTest(pages=bad_pages), self.assertRaises(ValueError):
                self.store.finish_scan(running, items=(), pages=bad_pages, complete=True, now=NOW)
        with self.assertRaises(ValueError):
            self.store.finish_scan(
                running,
                items=(("same", "one"), ("same", "two")),
                pages=1,
                complete=True,
                now=NOW,
            )
        result = self.store.finish_scan(
            running,
            items=(("native-1", "owner/repo"),),
            pages=1,
            complete=True,
            warnings=("degraded",),
            now=NOW + timedelta(minutes=1),
        )
        self.assertEqual(result["status"], "partial")
        current = self.store.latest_scan("github", "identity", NOW + timedelta(minutes=2))
        self.assertEqual(current["freshness"], "stale")
        self.assertEqual(current["warnings"], ["degraded"])
        self.assertEqual(self.store.scan_history("github")[0]["warnings"], ["degraded"])
        with self.assertRaises(WorkflowError):
            self.store.finish_scan(running, items=(), pages=0, complete=True, now=NOW)

    def test_complete_scan_history_and_rename_detection(self):
        first = self.store.start_scan("github", "installation:7", NOW)
        self.store.finish_scan(
            first,
            items=(("42", "owner/old"),),
            pages=1,
            complete=True,
            now=NOW + timedelta(seconds=1),
        )
        second = self.store.start_scan("github", "installation:7", NOW + timedelta(minutes=1))
        result = self.store.finish_scan(
            second,
            items=(("42", "owner/new"),),
            pages=1,
            complete=True,
            now=NOW + timedelta(minutes=2),
        )
        self.assertEqual(
            result["renames"], [{"provider_id": "42", "from": "owner/old", "to": "owner/new"}]
        )
        self.assertFalse(result["deletions_inferred"])
        self.assertEqual(self.store.scan_history("github")[0]["status"], "complete")

    def test_partial_scan_never_reconciles_deletions_or_renames(self):
        first = self.store.start_scan("github", "identity", NOW)
        self.store.finish_scan(first, items=(("42", "owner/old"),), pages=1, complete=True, now=NOW)
        second = self.store.start_scan("github", "identity", NOW + timedelta(minutes=1))
        result = self.store.finish_scan(
            second,
            items=(),
            pages=1,
            complete=False,
            warnings=("rate limited",),
            now=NOW + timedelta(minutes=2),
        )
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["renames"], [])
        self.assertFalse(result["deletions_inferred"])

    def test_scan_cannot_be_finalised_twice_or_duplicate_ids(self):
        scan = self.store.start_scan("github", "identity", NOW)
        with self.assertRaises(ValueError):
            self.store.finish_scan(
                scan, items=(("1", "a/b"), ("1", "a/c")), pages=1, complete=True, now=NOW
            )
        self.store.finish_scan(scan, items=(), pages=1, complete=True, now=NOW)
        with self.assertRaises(WorkflowError):
            self.store.finish_scan(scan, items=(), pages=1, complete=True, now=NOW)

    def test_snapshot_is_idempotent_for_same_revision(self):
        one = self.store.store_snapshot(
            provider="github",
            native_id="42",
            full_name="a/b",
            revision="sha1",
            tree=[],
            facts={"README.md": "hello"},
            observed_at=NOW,
        )
        two = self.store.store_snapshot(
            provider="github",
            native_id="42",
            full_name="a/b",
            revision="sha1",
            tree=[],
            facts={"README.md": "hello"},
            observed_at=NOW,
        )
        self.assertEqual(one, two)
        self.assertEqual(
            self.store.latest_snapshot("github", "42")["facts"], {"README.md": "hello"}
        )

    def test_workflow_scope_and_budget_inputs_fail_closed(self):
        invalid_grants = [
            {"actions": ()},
            {"actions": ("write_everything",)},
            {"data_classes": ()},
            {"data_classes": ("top-secret",)},
            {"expires_at": NOW - timedelta(seconds=1)},
        ]
        for overrides in invalid_grants:
            args = {
                "agent_id": "agent-1",
                "resource_id": "repo-1",
                "actions": ("read_source",),
                "data_classes": ("internal",),
                "expires_at": NOW + timedelta(hours=1),
                "owner_id": "owner-1",
                "now": NOW,
            } | overrides
            with self.subTest(grant=overrides), self.assertRaises(ValueError):
                self.store.grant_access(**args)
        self.grant()
        valid_task = {
            "owner_id": "owner-1",
            "agent_id": "agent-1",
            "objective": "work",
            "targets": {"repo-1": "base"},
            "acceptance_criteria": ("done",),
            "budget": 1,
            "deadline": NOW + timedelta(hours=1),
            "now": NOW,
        }
        for overrides in (
            {"targets": {}},
            {"acceptance_criteria": ()},
            {"budget": True},
            {"budget": 1_000_001},
            {"deadline": NOW},
        ):
            with self.subTest(task=overrides), self.assertRaises(ValueError):
                self.store.create_task(**(valid_task | overrides))
        for unsafe in ({}, {"../escape": "x"}, {"/absolute": "x"}, {"a\\b": "x"}, {"a\x00b": "x"}):
            with self.subTest(patch=unsafe), self.assertRaises(ValueError):
                self.store._safe_patch(unsafe)
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="modify_external",
                data_class="restricted",
                now=NOW,
            )
        )
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="read_source",
                data_class="internal",
                now=NOW + timedelta(hours=2),
            )
        )

    def test_apply_expires_approval_and_rejects_revoked_grant(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/a.py": "pass"},
            now=NOW,
        )
        self.store.approve_proposal(
            proposal_id=proposal_id,
            owner_id="owner-1",
            expected_digest=digest,
            ttl_seconds=1,
            now=NOW,
        )
        with self.assertRaises(ScopeDenied):
            self.store.apply_proposal(
                proposal_id=proposal_id,
                current_revision=lambda _resource: "base-sha-1",
                apply=lambda *_args: {"ok": True},
                now=NOW + timedelta(seconds=2),
            )
        self.assertEqual(self.store._proposal_status(proposal_id), "expired")

        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/b.py": "pass"},
            now=NOW,
        )
        self.store.approve_proposal(
            proposal_id=proposal_id,
            owner_id="owner-1",
            expected_digest=digest,
            now=NOW,
        )
        # Revoke every grant for this identity, including the earlier test task's grant;
        # apply_proposal must re-check effective authority, not trust old approval alone.
        with self.store._connect() as db:
            grant_ids = [
                row[0]
                for row in db.execute(
                    "SELECT grant_id FROM agent_grants WHERE agent_id=?", ("agent-1",)
                ).fetchall()
            ]
        for grant_id in grant_ids:
            self.store.revoke_access(grant_id, "owner-1", NOW)
        with self.assertRaises(ScopeDenied):
            self.store.apply_proposal(
                proposal_id=proposal_id,
                current_revision=lambda _resource: "base-sha-1",
                apply=lambda *_args: {"ok": True},
                now=NOW,
            )
        self.assertEqual(self.store._proposal_status(proposal_id), "approved")

    def test_agent_grant_is_resource_action_and_expiry_scoped(self):
        self.grant(actions=("read_source",))
        self.assertTrue(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="read_source",
                data_class="internal",
                now=NOW,
            )
        )
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-2",
                action="read_source",
                data_class="internal",
                now=NOW,
            )
        )
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="modify_external",
                data_class="internal",
                now=NOW,
            )
        )
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="read_source",
                data_class="internal",
                now=NOW + timedelta(hours=2),
            )
        )

    def test_only_grant_owner_can_revoke_it(self):
        grant_id = self.grant()
        principals = {
            "owner-1-token": SimpleNamespace(subject="owner-1", roles=frozenset({"owner"})),
            "owner-2-token": SimpleNamespace(subject="owner-2", roles=frozenset({"owner"})),
        }
        service = PortfolioWorkflowService(self.store, lambda token: principals.get(token))
        with self.assertRaises(WorkflowError):
            service.revoke_access("owner-2-token", grant_id, NOW)
        self.assertTrue(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="local_analysis",
                data_class="internal",
                now=NOW,
            )
        )
        with self.store._connect() as db:
            grant = db.execute(
                "SELECT created_by,revoked_at FROM agent_grants WHERE grant_id=?", (grant_id,)
            ).fetchone()
            revoke_events = db.execute(
                "SELECT COUNT(*) FROM workflow_audit WHERE event_json LIKE '%grant.revoked%'"
            ).fetchone()[0]
        self.assertEqual(grant["created_by"], "owner-1")
        self.assertIsNone(grant["revoked_at"])
        self.assertEqual(revoke_events, 0)
        self.assertTrue(self.store.audit_valid())
        service.revoke_access("owner-1-token", grant_id, NOW)
        self.assertTrue(self.store.audit_valid())

    def test_revocation_is_audited_and_immediate(self):
        grant_id = self.grant()
        self.assertTrue(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="local_analysis",
                data_class="internal",
                now=NOW,
            )
        )
        self.store.revoke_access(grant_id, "owner-1", NOW)
        self.assertFalse(
            self.store.check_access(
                agent_id="agent-1",
                resource_id="repo-1",
                action="local_analysis",
                data_class="internal",
                now=NOW,
            )
        )
        self.assertTrue(self.store.audit_valid())

    def test_task_requires_grant_for_every_target(self):
        self.grant()
        with self.assertRaises(ScopeDenied):
            self.store.create_task(
                owner_id="owner-1",
                agent_id="agent-1",
                objective="x",
                targets={"repo-1": "sha1", "repo-2": "sha2"},
                acceptance_criteria=("done",),
                budget=1,
                deadline=NOW + timedelta(hours=1),
                now=NOW,
            )

    def test_proposal_requires_exact_task_revision_and_grant(self):
        task_id = self.task()
        with self.assertRaises(RevisionConflict):
            self.store.submit_proposal(
                task_id=task_id,
                agent_id="agent-1",
                resource_id="repo-1",
                base_revision="stale",
                patch={"src/a.py": "pass"},
                now=NOW,
            )
        with self.assertRaises(ValueError):
            self.store.submit_proposal(
                task_id=task_id,
                agent_id="agent-1",
                resource_id="repo-1",
                base_revision="base-sha-1",
                patch={"../escape.py": "bad"},
                now=NOW,
            )

    def test_approval_binds_digest_and_owner(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/a.py": "print('safe')"},
            now=NOW,
        )
        with self.assertRaises(ScopeDenied):
            self.store.approve_proposal(
                proposal_id=proposal_id, owner_id="other", expected_digest=digest, now=NOW
            )
        with self.assertRaises(ScopeDenied):
            self.store.approve_proposal(
                proposal_id=proposal_id, owner_id="owner-1", expected_digest="sha256:wrong", now=NOW
            )
        self.store.approve_proposal(
            proposal_id=proposal_id, owner_id="owner-1", expected_digest=digest, now=NOW
        )
        self.assertTrue(self.store.audit_valid())

    def test_apply_requires_fresh_revision_and_grant(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/a.py": "pass"},
            now=NOW,
        )
        self.store.approve_proposal(
            proposal_id=proposal_id, owner_id="owner-1", expected_digest=digest, now=NOW
        )
        with self.assertRaises(RevisionConflict):
            self.store.apply_proposal(
                proposal_id=proposal_id,
                current_revision=lambda _: "new-sha",
                apply=lambda *args: {"ok": True},
                now=NOW,
            )
        self.assertEqual(self.store._proposal_status(proposal_id), "conflict")

    def test_apply_callback_failure_requires_reconciliation_not_retry(self):
        task_id = self.task()
        proposal_id, digest = self.store.submit_proposal(
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/a.py": "pass"},
            now=NOW,
        )
        self.store.approve_proposal(
            proposal_id=proposal_id, owner_id="owner-1", expected_digest=digest, now=NOW
        )
        with self.assertRaises(WorkflowError):
            self.store.apply_proposal(
                proposal_id=proposal_id,
                current_revision=lambda _: "base-sha-1",
                apply=lambda *args: (_ for _ in ()).throw(TimeoutError()),
                now=NOW,
            )
        self.assertEqual(self.store._proposal_status(proposal_id), "reconciliation_required")

    def test_authenticated_service_rejects_role_spoofing(self):
        principals = {
            "owner-token": SimpleNamespace(subject="owner-1", roles=frozenset({"owner"})),
            "agent-token": SimpleNamespace(subject="agent-1", roles=frozenset({"agent"})),
        }
        service = PortfolioWorkflowService(self.store, lambda token: principals.get(token))
        with self.assertRaises(ScopeDenied):
            service.grant_access(
                "agent-token",
                agent_id="agent-1",
                resource_id="repo-1",
                actions=("read_source",),
                data_classes=("internal",),
                expires_at=NOW + timedelta(hours=1),
            )
        with self.assertRaises(ScopeDenied):
            service.submit_proposal(
                "agent-token",
                task_id="task-x",
                agent_id="other-agent",
                resource_id="repo-1",
                base_revision="sha",
                patch={"a.py": "pass"},
            )

    def test_authenticated_owner_can_approve_and_apply_once(self):
        principals = {
            "owner-token": SimpleNamespace(subject="owner-1", roles=frozenset({"owner"})),
            "agent-token": SimpleNamespace(subject="agent-1", roles=frozenset({"agent"})),
        }
        service = PortfolioWorkflowService(self.store, lambda token: principals.get(token))
        service.grant_access(
            "owner-token",
            agent_id="agent-1",
            resource_id="repo-1",
            actions=("local_analysis", "create_draft", "modify_external"),
            data_classes=("internal",),
            expires_at=NOW + timedelta(hours=1),
            now=NOW,
        )
        task_id = service.create_task(
            "owner-token",
            agent_id="agent-1",
            objective="change one file",
            targets={"repo-1": "base-sha-1"},
            acceptance_criteria=("change is verified",),
            budget=10,
            deadline=NOW + timedelta(minutes=30),
            now=NOW,
        )
        proposal_id, digest = service.submit_proposal(
            "agent-token",
            task_id=task_id,
            agent_id="agent-1",
            resource_id="repo-1",
            base_revision="base-sha-1",
            patch={"src/a.py": "pass"},
            now=NOW,
        )
        service.approve_proposal(
            "owner-token", proposal_id=proposal_id, expected_digest=digest, now=NOW
        )
        result = service.apply_proposal(
            "owner-token",
            proposal_id=proposal_id,
            current_revision=lambda _: "base-sha-1",
            apply=lambda resource, revision, patch: {"new_revision": "new-sha"},
            now=NOW,
        )
        self.assertEqual(result["status"], "applied")
        with self.assertRaises(ScopeDenied):
            service.apply_proposal(
                "owner-token",
                proposal_id=proposal_id,
                current_revision=lambda _: "new-sha",
                apply=lambda *args: {"new_revision": "another"},
                now=NOW,
            )

    def test_secret_shaped_patch_is_rejected_before_persistence_or_materialisation(self):
        task_id = self.task()
        secret_value = "do-not-store-this-value"
        with self.assertRaisesRegex(ValueError, "secret-shaped") as raised:
            self.store.submit_proposal(
                task_id=task_id,
                agent_id="agent-1",
                resource_id="repo-1",
                base_revision="base-sha-1",
                patch={"config.py": f'API_TOKEN = "{secret_value}"\\n'},
                now=NOW,
            )
        self.assertNotIn(secret_value, str(raised.exception))
        with self.store._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM proposals").fetchone()[0], 0)

        manager = WorkspaceManager(Path(self.tmp.name) / "secret-workspaces")
        with self.assertRaisesRegex(ValueError, "secret-shaped"):
            manager.materialise(
                "task-1", "proposal-1", {"config.py": f'API_TOKEN = "{secret_value}"'}
            )
        self.assertFalse((Path(self.tmp.name) / "secret-workspaces" / "task-1").exists())

    def test_workspace_bounds_and_symlink_traversal_are_rejected(self):
        with self.assertRaises(ValueError):
            WorkspaceManager(self.tmp.name, max_files=0)
        manager = WorkspaceManager(Path(self.tmp.name) / "bounded", max_files=1, max_bytes=4)
        with self.assertRaises(ValueError):
            manager.materialise("../task", "proposal", {"a.txt": "x"})
        with self.assertRaises(WorkflowError):
            manager.materialise("task", "proposal", {"a.txt": "12345"})

        workspace = manager.root / "task" / "proposal"
        workspace.mkdir(parents=True)
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (workspace / "nested").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(WorkflowError, "symlink"):
            manager.materialise("task", "proposal", {"nested/file.txt": "x"})

        workspace = manager.root / "task-2" / "proposal"
        workspace.mkdir(parents=True)
        target = workspace / "link.txt"
        target.symlink_to(outside / "target")
        with self.assertRaisesRegex(WorkflowError, "target is a symlink"):
            manager.materialise("task-2", "proposal", {"link.txt": "x"})
        (workspace / "new.txt.odp-tmp").write_text("reserved", encoding="utf-8")
        with self.assertRaisesRegex(WorkflowError, "temporary path already exists"):
            manager.materialise("task-2", "proposal", {"new.txt": "x"})

    def test_workspace_materialises_proposal_without_running_it(self):
        manager = WorkspaceManager(Path(self.tmp.name) / "workspaces")
        workspace = manager.materialise("task-1", "proposal-1", {"src/module.py": "value = 1\n"})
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
        result = inspect_repository_tree(
            tree, lambda p: calls.append(p) or "data", revision="abc123"
        )
        self.assertEqual(set(calls), {"README.md", "pyproject.toml"})
        self.assertFalse(result["execution_performed"])
        self.assertEqual(result["source_revision"], "abc123")

    def test_context_packet_has_revision_evidence_and_no_authority(self):
        snapshot = inspect_repository_tree(
            [{"path": "README.md", "type": "blob", "mode": "100644", "size": 5, "sha": "a"}],
            lambda _: "hello",
            revision="abc123",
        )
        packet = build_context_packet(repository="owner/repo", revision="abc123", snapshot=snapshot)
        self.assertEqual(packet["source_revision"], "abc123")
        self.assertEqual(packet["evidence"][0]["blob_sha"], "a")
        self.assertIn("no resource access", packet["permissions"])
        self.assertIn("untrusted data", packet["untrusted_content_notice"])


if __name__ == "__main__":
    unittest.main()
