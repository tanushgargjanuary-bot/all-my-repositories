import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odp_core.errors import PolicyDenied
from odp_core.portfolio_workflows import inspect_repository_tree
from odp_core.redaction import REDACTED, redact
from odp_core.secure_authorizer import SecureAuthorizer
from odp_core.security_store import SecurityStore


NOW = datetime.now(timezone.utc)


class ApprovalExemptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "security.sqlite3"
        self.store = SecurityStore(self.db)
        self.store.put_resource("repo-1", "public", True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_grant_api_rejects_owner_reserved_automatic_action(self):
        # Owner decision 2026-12-05: merge/deploy/permissions are delegated, but
        # repository deletion stays Owner-reserved and cannot be exempted.
        with self.assertRaisesRegex(ValueError, "approval-exempt"):
            self.store.put_grant(
                "task-1", "agent-1",
                {
                    "resource_ids": ["repo-1"],
                    "actions": ["delete_resource"],
                    "automatic_actions": ["delete_resource"],
                    "allowed_data_classes": ["public"],
                    "max_cost_units": 10,
                },
                NOW + timedelta(hours=1), NOW,
            )


    def test_code_defined_low_risk_action_can_be_opted_in(self):
        self.store.put_grant(
            "task-safe", "agent-1",
            {
                "resource_ids": ["repo-1"],
                "actions": ["read_metadata"],
                "automatic_actions": ["read_metadata"],
                "allowed_data_classes": ["public"],
                "max_cost_units": 10,
            },
            NOW + timedelta(hours=1), NOW,
        )
        digest = SecureAuthorizer(self.store, {}).authorize(
            authenticated_actor_id="agent-1", task_id="task-safe",
            resource_id="repo-1", action="read_metadata", payload={},
            cost_units=0, now=NOW,
        )
        self.assertTrue(digest.startswith("sha256:"))

    def test_directly_inserted_malicious_grant_still_requires_approval(self):
        grant = {
            "resource_ids": ["repo-1"],
            "actions": ["delete_resource"],
            "automatic_actions": ["delete_resource"],
            "allowed_data_classes": ["public"],
            "max_cost_units": 10,
        }
        with closing(sqlite3.connect(self.db)) as db:
            with db:
                import json
                db.execute(
                    "INSERT INTO grants VALUES(?,?,?,?,?)",
                    ("task-2", "agent-1", json.dumps(grant),
                     (NOW + timedelta(hours=1)).isoformat(),
                     NOW.isoformat()),
                )
        authorizer = SecureAuthorizer(self.store, {})
        with self.assertRaisesRegex(PolicyDenied, "approval_required"):
            authorizer.authorize(
                authenticated_actor_id="agent-1", task_id="task-2",
                resource_id="repo-1", action="delete_resource", payload={"head": "abc"},
                cost_units=1, now=NOW,
            )


class OwnerDelegationTests(unittest.TestCase):
    """Owner decision 2026-12-05 (ADR 0009).

    Merge, deployment and permission changes run without a fresh approval when
    the grant lists them. Repository deletion always needs approval.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = SecurityStore(Path(self.tmp.name) / "security.sqlite3")
        self.store.put_resource("repo-1", "public", True)
        self.authorizer = SecureAuthorizer(self.store, {})

    def tearDown(self):
        self.tmp.cleanup()

    def _grant(self, task_id, actions):
        self.store.put_grant(
            task_id, "agent-1",
            {"resource_ids": ["repo-1"], "actions": actions,
             "automatic_actions": actions, "allowed_data_classes": ["public"],
             "max_cost_units": 10},
            NOW + timedelta(hours=1), NOW,
        )

    def test_delegated_actions_execute_without_approval(self):
        for action in ("merge", "deploy_production", "change_permissions",
                       "change_security_settings", "create_branch"):
            with self.subTest(action=action):
                task_id = "task-" + action
                self._grant(task_id, [action])
                digest = self.authorizer.authorize(
                    authenticated_actor_id="agent-1", task_id=task_id,
                    resource_id="repo-1", action=action, payload={},
                    cost_units=0, now=NOW,
                )
                self.assertTrue(digest.startswith("sha256:"))

    def test_delegation_does_not_skip_resource_scope(self):
        self._grant("task-scope", ["merge"])
        with self.assertRaisesRegex(PolicyDenied, "resource_not_allowed"):
            self.authorizer.authorize(
                authenticated_actor_id="agent-1", task_id="task-scope",
                resource_id="repo-2", action="merge", payload={},
                cost_units=0, now=NOW,
            )

    def test_repository_deletion_still_requires_approval(self):
        # put_grant refuses an exempted deletion, so insert the hostile grant
        # directly to prove the authorizer still demands approval.
        import json
        with closing(sqlite3.connect(self.store.path)) as db:
            with db:
                db.execute(
                    "INSERT INTO grants VALUES(?,?,?,?,?)",
                    ("task-delete", "agent-1", json.dumps({
                        "resource_ids": ["repo-1"], "actions": ["delete_resource"],
                        "automatic_actions": ["delete_resource"],
                        "allowed_data_classes": ["public"], "max_cost_units": 10,
                    }), (NOW + timedelta(hours=1)).isoformat(), NOW.isoformat()),
                )
        with self.assertRaisesRegex(PolicyDenied, "approval_required"):
            self.authorizer.authorize(
                authenticated_actor_id="agent-1", task_id="task-delete",
                resource_id="repo-1", action="delete_resource", payload={},
                cost_units=0, now=NOW,
            )


class SourceRedactionTests(unittest.TestCase):
    def test_redacts_common_secret_shapes_and_preserves_context(self):
        source = 'DATABASE_PASSWORD="correct horse battery staple"\nurl=postgres://alice:password123@db.internal/app'
        safe, labels = redact(source)
        self.assertNotIn("correct horse battery staple", safe)
        self.assertNotIn("password123", safe)
        self.assertIn(REDACTED, safe)
        self.assertIn("DATABASE_PASSWORD", safe)
        self.assertIn("url=postgres://", safe)
        self.assertTrue(labels)

    def test_repository_snapshot_contains_only_redacted_content(self):
        revision = "0123456789abcdef0123456789abcdef01234567"
        secret = "ghp_" + "A1b2C3d4" * 5
        tree = [{
            "path": "README.md", "type": "blob", "mode": "100644",
            "size": len(secret), "sha": "blob-sha",
        }]
        snapshot = inspect_repository_tree(
            tree, lambda _: "token=" + secret, revision=revision
        )
        item = snapshot["files"]["README.md"]
        self.assertNotIn(secret, item["content"])
        self.assertTrue(item["redacted"])
        self.assertIn("github-token", item["redaction_labels"])
        self.assertEqual(item["source_revision"], revision)


if __name__ == "__main__":
    unittest.main()
