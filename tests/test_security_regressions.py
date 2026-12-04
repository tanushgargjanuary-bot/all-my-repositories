import sqlite3
import tempfile
import unittest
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

    def test_grant_api_rejects_high_risk_automatic_action(self):
        with self.assertRaisesRegex(ValueError, "approval-exempt"):
            self.store.put_grant(
                "task-1", "agent-1",
                {
                    "resource_ids": ["repo-1"],
                    "actions": ["merge"],
                    "automatic_actions": ["merge"],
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
            "actions": ["merge"],
            "automatic_actions": ["merge"],
            "allowed_data_classes": ["public"],
            "max_cost_units": 10,
        }
        with sqlite3.connect(self.db) as db:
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
                resource_id="repo-1", action="merge", payload={"head": "abc"},
                cost_units=1, now=NOW,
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
