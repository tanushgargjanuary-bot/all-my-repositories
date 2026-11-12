import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from odp_core.errors import PolicyDenied
from odp_core.secure_authorizer import SecureAuthorizer
from odp_core.security_store import SecurityStore, approval_signature, request_digest

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)
KEY = b"k" * 32


class DurableSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "state.sqlite3"
        self.store = SecurityStore(self.db)
        self.store.put_resource("repo1", "public", True)
        self.store.put_grant(
            "t1",
            "agent1",
            {
                "resource_ids": ["repo1"],
                "actions": ["read_metadata", "merge"],
                "automatic_actions": ["read_metadata"],
                "allowed_data_classes": ["public", "internal"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def approval(self, approval_id="a1", action="merge", digest=None):
        digest = digest or request_digest(
            task_id="t1",
            actor_id="agent1",
            resource_id="repo1",
            action=action,
            payload={"head": "abc"},
            cost_units=2,
        )
        expiry = NOW + timedelta(minutes=5)
        sig = approval_signature(
            key=KEY,
            approval_id=approval_id,
            approver_id="owner",
            task_id="t1",
            actor_id="agent1",
            resource_id="repo1",
            action=action,
            digest=digest,
            expires_at=expiry,
        )
        self.store.issue_approval(
            approval_id=approval_id,
            approver_id="owner",
            task_id="t1",
            actor_id="agent1",
            resource_id="repo1",
            action=action,
            digest=digest,
            expires_at=expiry,
            signature=sig,
        )
        return {"approval_id": approval_id, "approver_id": "owner", "signature": sig}

    def test_memory_database_is_rejected_for_durable_security(self):
        with self.assertRaises(ValueError):
            SecurityStore(":memory:")

    def test_digest_is_order_independent(self):
        a = request_digest(
            task_id="t1",
            actor_id="a",
            resource_id="r",
            action="merge",
            payload={"x": 1, "y": 2},
            cost_units=2,
        )
        b = request_digest(
            task_id="t1",
            actor_id="a",
            resource_id="r",
            action="merge",
            payload={"y": 2, "x": 1},
            cost_units=2,
        )
        self.assertEqual(a, b)

    def test_digest_rejects_nan(self):
        with self.assertRaises(ValueError):
            request_digest(
                task_id="t",
                actor_id="a",
                resource_id="r",
                action="x",
                payload={"bad": float("nan")},
                cost_units=1,
            )

    def test_approval_survives_restart_and_consumes_once(self):
        token = self.approval()
        digest = request_digest(
            task_id="t1",
            actor_id="agent1",
            resource_id="repo1",
            action="merge",
            payload={"head": "abc"},
            cost_units=2,
        )
        auth = SecureAuthorizer(SecurityStore(self.db), {"owner": KEY})
        self.assertEqual(
            auth.authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="merge",
                payload={"head": "abc"},
                cost_units=2,
                approval=token,
                now=NOW,
            ),
            digest,
        )
        with self.assertRaises(PolicyDenied):
            auth.authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="merge",
                payload={"head": "abc"},
                cost_units=2,
                approval=token,
                now=NOW,
            )

    def test_approval_rejects_changed_payload(self):
        token = self.approval()
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="merge",
                payload={"head": "changed"},
                cost_units=2,
                approval=token,
                now=NOW,
            )

    def test_wrong_signing_key_rejected(self):
        token = self.approval()
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": b"x" * 32}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="merge",
                payload={"head": "abc"},
                cost_units=2,
                approval=token,
                now=NOW,
            )

    def test_approval_is_single_use_under_concurrency(self):
        token = self.approval()
        results = []
        barrier = threading.Barrier(2)

        def run():
            barrier.wait()
            try:
                SecureAuthorizer(SecurityStore(self.db), {"owner": KEY}).authorize(
                    authenticated_actor_id="agent1",
                    task_id="t1",
                    resource_id="repo1",
                    action="merge",
                    payload={"head": "abc"},
                    cost_units=2,
                    approval=token,
                    now=NOW,
                )
                results.append("allow")
            except PolicyDenied:
                results.append("deny")

        threads = [threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertCountEqual(results, ["allow", "deny"])

    def test_audit_chain_detects_tampering(self):
        self.store.append_audit({"action": "read", "decision": "allow"})
        self.store.append_audit({"action": "merge", "decision": "deny"})
        self.assertTrue(self.store.verify_audit_chain())
        with self.store._connect() as db:
            db.execute("UPDATE audit_events SET event_json='{}' WHERE sequence=1")
        self.assertFalse(self.store.verify_audit_chain())

    def test_denied_decisions_are_audited(self):
        auth = SecureAuthorizer(self.store, {"owner": KEY})
        with self.assertRaises(PolicyDenied):
            auth.authorize(
                authenticated_actor_id="agent1",
                task_id="missing",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )
        self.assertEqual(self.store.audit_count(), 1)
        self.assertTrue(self.store.verify_audit_chain())

    def test_restricted_data_is_denied(self):
        self.store.put_resource("repo1", "restricted", True)
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )

    def test_caller_cannot_downgrade_resource_classification(self):
        self.store.put_resource("repo1", "restricted", True)
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )

    def test_unknown_and_inactive_resources_are_denied(self):
        self.store.put_resource("repo1", "public", False)
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )
        with self.assertRaises(PolicyDenied):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="missing",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )

    def test_grant_expiry_and_actor_binding(self):
        auth = SecureAuthorizer(self.store, {"owner": KEY})
        with self.assertRaises(PolicyDenied):
            auth.authorize(
                authenticated_actor_id="other",
                task_id="t1",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW,
            )
        with self.assertRaises(PolicyDenied):
            auth.authorize(
                authenticated_actor_id="agent1",
                task_id="t1",
                resource_id="repo1",
                action="read_metadata",
                payload={},
                cost_units=0,
                now=NOW + timedelta(hours=2),
            )


if __name__ == "__main__":
    unittest.main()
