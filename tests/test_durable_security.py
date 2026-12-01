import sqlite3
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from odp_core.errors import PolicyDenied
from odp_core.models import (
    AUTOMATIC_ACTIONS,
    Action,
    ActionRequest,
    Actor,
    DataClass,
    Resource,
    TaskGrant,
)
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

    def test_both_engines_agree_on_every_action(self):
        """Divergence between the two authorisers is a silent security bug.

        ``PolicyEngine`` is the reference implementation; ``SecureAuthorizer`` is the
        runtime path. Both read ``AUTOMATIC_ACTIONS``, so for every action in the enum
        the two must agree on whether approval is required, and neither may exempt a
        high-risk action.
        """
        from odp_core.policy import PolicyEngine

        self.store.put_grant(
            "t-all",
            "agent1",
            {
                "resource_ids": ["repo1"],
                "actions": [action.value for action in Action],
                "automatic_actions": [action.value for action in AUTOMATIC_ACTIONS],
                "allowed_data_classes": ["public", "internal"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        engine = PolicyEngine(
            grants={
                "t-all": TaskGrant(
                    task_id="t-all",
                    actor_id="agent1",
                    resource_ids=frozenset({"repo1"}),
                    actions=frozenset(Action),
                    allowed_data_classes=frozenset({DataClass.PUBLIC, DataClass.INTERNAL}),
                    max_cost_units=50,
                    expires_at=NOW + timedelta(hours=1),
                )
            },
            trusted_approvers=frozenset({"owner"}),
        )
        durable = SecureAuthorizer(self.store, {"owner": KEY})
        for action in Action:
            with self.subTest(action=action.value):
                reference = engine.evaluate(
                    ActionRequest(
                        task_id="t-all",
                        actor=Actor("agent1", "agent"),
                        resource=Resource("repo1", "github", DataClass.PUBLIC),
                        action=action,
                        request_digest="digest",
                        cost_units=2,
                    ),
                    NOW,
                )
                exempt = action in AUTOMATIC_ACTIONS
                self.assertEqual(exempt, not reference.approval_required, action.value)
                try:
                    durable.authorize(
                        authenticated_actor_id="agent1",
                        task_id="t-all",
                        resource_id="repo1",
                        action=action.value,
                        payload={},
                        cost_units=1,
                        now=NOW,
                    )
                except PolicyDenied as denied:
                    self.assertFalse(exempt, f"{action.value}: {denied}")
                    self.assertTrue(reference.approval_required, action.value)
                else:
                    self.assertTrue(exempt, f"{action.value} was allowed without approval")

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

    # ------------------------------------------------------------------ #
    # Approval exemptions are defined in code, never in grant data.
    # ------------------------------------------------------------------ #

    def test_automatic_action_needs_no_approval(self):
        """A grant may opt in to a safe action; the safe set comes from the code."""
        digest = SecureAuthorizer(self.store, {"owner": KEY}).authorize(
            authenticated_actor_id="agent1",
            task_id="t1",
            resource_id="repo1",
            action="read_metadata",
            payload={},
            cost_units=0,
            approval=None,
            now=NOW,
        )
        self.assertTrue(digest.startswith("sha256:"))

    def test_grant_cannot_exempt_a_high_risk_action_from_approval(self):
        """The regression this guards: a grant that declares `merge` automatic.

        ``put_grant`` refuses to write such a row, so this inserts it directly. That is
        the point: even a row written by a migration, an older build or a compromised
        process must not lift the approval requirement.
        """
        import json

        from odp_core.security_store import canonical_json
        from odp_core.security_store import request_digest as _digest

        payload = {"head": "abc"}
        grant = {
            "resource_ids": ["repo1"],
            "actions": ["merge"],
            "automatic_actions": ["merge"],
            "allowed_data_classes": ["public"],
            "max_cost_units": 50,
        }
        with sqlite3.connect(self.db) as raw:
            raw.execute(
                "INSERT INTO grants VALUES(?,?,?,?,?)",
                (
                    "t2",
                    "agent1",
                    canonical_json(grant).decode(),
                    (NOW + timedelta(hours=1)).isoformat(timespec="microseconds"),
                    NOW.isoformat(timespec="microseconds"),
                ),
            )
        self.assertTrue(
            json.loads(canonical_json(grant))["automatic_actions"],
            "fixture must actually claim the exemption",
        )
        self.assertTrue(
            _digest(
                task_id="t2",
                actor_id="agent1",
                resource_id="repo1",
                action="merge",
                payload=payload,
                cost_units=1,
            )
        )
        with self.assertRaisesRegex(PolicyDenied, "approval_required|cannot mark"):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t2",
                resource_id="repo1",
                action="merge",
                payload={"head": "abc"},
                cost_units=1,
                approval=None,
                now=NOW,
            )

    def test_grant_write_rejects_an_unsafe_automatic_action(self):
        with self.assertRaisesRegex(ValueError, "approval-exempt"):
            self.store.put_grant(
                "t3",
                "agent1",
                {
                    "resource_ids": ["repo1"],
                    "actions": ["change_permissions"],
                    "automatic_actions": ["change_permissions"],
                    "allowed_data_classes": ["public"],
                    "max_cost_units": 50,
                },
                NOW + timedelta(hours=1),
                NOW,
            )

    def test_a_grant_cannot_exempt_an_action_it_is_not_allowed_to_perform_either(self):
        """Belt and braces: exempting an action outside the grant's scope is inert."""
        self.store.put_grant(
            "t4",
            "agent1",
            {
                "resource_ids": ["repo1"],
                "actions": ["read_metadata"],
                "automatic_actions": ["read_metadata"],
                "allowed_data_classes": ["public"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        with self.assertRaisesRegex(PolicyDenied, "action_not_allowed"):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(
                authenticated_actor_id="agent1",
                task_id="t4",
                resource_id="repo1",
                action="merge",
                payload={},
                cost_units=0,
                now=NOW,
            )

    def test_restricted_and_out_of_scope_data_classes_are_denied(self):
        """Classification comes from the store, so a grant cannot claim it."""
        self.store.put_resource("repo-restricted", "restricted", True)
        self.store.put_grant(
            "t-res",
            "agent1",
            {
                "resource_ids": ["repo-restricted"],
                "actions": ["read_source"],
                "automatic_actions": ["read_source"],
                # Even an explicit "restricted" here must not help: the store says
                # restricted is blocked outright.
                "allowed_data_classes": ["restricted"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        self._assert_denied(
            "data_class_not_allowed", task_id="t-res", resource_id="repo-restricted"
        )
        self.store.put_resource("repo-confidential", "confidential", True)
        self.store.put_grant(
            "t-conf",
            "agent1",
            {
                "resource_ids": ["repo-confidential"],
                "actions": ["read_source"],
                "automatic_actions": ["read_source"],
                "allowed_data_classes": ["public"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        self._assert_denied(
            "data_class_not_allowed", task_id="t-conf", resource_id="repo-confidential"
        )

    # ------------------------------------------------------------------ #
    # Every denial path is reachable and audited.
    # ------------------------------------------------------------------ #

    def _assert_denied(self, expected_code, **overrides):
        kwargs = {
            "authenticated_actor_id": "agent1",
            "task_id": "t1",
            "resource_id": "repo1",
            "action": "read_metadata",
            "payload": {},
            "cost_units": 0,
            "approval": None,
            "now": NOW,
        }
        kwargs.update(overrides)
        before = self.store.audit_count()
        with self.assertRaisesRegex(PolicyDenied, expected_code):
            SecureAuthorizer(self.store, {"owner": KEY}).authorize(**kwargs)
        self.assertEqual(self.store.audit_count(), before + 1, "denials must be audited")

    def test_naive_clock_and_missing_identity_are_denied(self):
        from datetime import datetime as naive_datetime

        self._assert_denied(
            "timezone-aware clock",
            now=naive_datetime(2026, 11, 10, 12, 0),  # noqa: DTZ001
        )
        self._assert_denied("identity", authenticated_actor_id="")

    def test_unknown_and_inactive_resources_are_denied_by_the_durable_store(self):
        self.store.put_grant(
            "t-ghost",
            "agent1",
            {
                "resource_ids": ["ghost"],
                "actions": ["read_metadata"],
                "automatic_actions": ["read_metadata"],
                "allowed_data_classes": ["public"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        # Allowlisted in the grant, but never classified: the store is the authority.
        self._assert_denied("resource_unknown", task_id="t-ghost", resource_id="ghost")
        self.store.put_resource("repo-inactive", "public", False)
        self.store.put_grant(
            "t5",
            "agent1",
            {
                "resource_ids": ["repo-inactive"],
                "actions": ["read_metadata"],
                "automatic_actions": ["read_metadata"],
                "allowed_data_classes": ["public"],
                "max_cost_units": 50,
            },
            NOW + timedelta(hours=1),
            NOW,
        )
        self._assert_denied("resource_inactive", task_id="t5", resource_id="repo-inactive")

    def test_invalid_cost_shapes_are_denied(self):
        for cost in (True, "1"):
            with self.subTest(cost=cost):
                self._assert_denied("invalid_cost", cost_units=cost)
        self._assert_denied("cost_limit_exceeded", cost_units=-1)

    def test_store_rejects_invalid_identifiers_and_classifications(self):
        from odp_core.security_store import approval_signature, canonical_json

        with self.assertRaises(ValueError):
            self.store.put_resource("", "public")
        with self.assertRaises(ValueError):
            self.store.put_resource("repo9", "secret-squirrel")
        self.assertIsNone(self.store.get_resource("never-registered"))
        with self.assertRaises(ValueError):
            self.store.put_grant("", "agent1", {}, NOW + timedelta(hours=1))
        with self.assertRaises(TypeError):
            self.store.put_grant("t9", "agent1", ["not", "a", "mapping"], NOW)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.store.put_grant(
                "t9", "agent1", {"automatic_actions": "read_metadata"}, NOW + timedelta(hours=1)
            )
        with self.assertRaises(ValueError):
            self.store.issue_approval(
                approval_id="",
                approver_id="owner",
                task_id="t1",
                actor_id="agent1",
                resource_id="repo1",
                action="merge",
                digest="d",
                expires_at=NOW,
                signature="s",
            )
        with self.assertRaises(ValueError):
            self.store.put_grant("t9", "agent1", {}, NOW.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            self.store.append_audit({"bad": float("inf")})
        with self.assertRaises(ValueError):
            request_digest(
                task_id="", actor_id="a", resource_id="r", action="x", payload={}, cost_units=1
            )
        with self.assertRaises(ValueError):
            request_digest(
                task_id="t", actor_id="a", resource_id="r", action="x", payload={}, cost_units=-2
            )
        with self.assertRaises(ValueError):
            approval_signature(
                key=b"short",
                approval_id="a",
                approver_id="owner",
                task_id="t",
                actor_id="agent",
                resource_id="r",
                action="merge",
                digest="d",
                expires_at=NOW,
            )
        self.assertEqual(canonical_json({"b": 1, "a": 2}), b'{"a":2,"b":1}')

    def test_approval_is_single_use_at_the_store_level(self):
        token = self.approval()
        digest = request_digest(
            task_id="t1",
            actor_id="agent1",
            resource_id="repo1",
            action="merge",
            payload={"head": "abc"},
            cost_units=2,
        )
        kwargs = {
            "approval_id": "a1",
            "approver_id": "owner",
            "task_id": "t1",
            "actor_id": "agent1",
            "resource_id": "repo1",
            "action": "merge",
            "digest": digest,
            "signature": token["signature"],
            "trusted_keys": {"owner": KEY},
            "now": NOW,
        }
        self.assertTrue(self.store.consume_approval(**kwargs))
        # The loser of a concurrent consume, and any later replay, must get False.
        self.assertFalse(self.store.consume_approval(**kwargs))
        self.assertFalse(
            self.store.consume_approval(**{**kwargs, "trusted_keys": {}, "approval_id": "a1"})
        )

    def test_audit_rejects_unserialisable_and_naive_expiry_values(self):
        with self.assertRaises(ValueError):
            self.store.append_audit({"bad": object()})
        with self.assertRaises(ValueError):
            # A row written without a timezone must not be silently treated as UTC.
            self.store.put_grant(
                "t-naive",
                "agent1",
                {},
                datetime(2026, 11, 10, 12, 0),  # noqa: DTZ001
            )
        with self.assertRaises(ValueError):
            self.store.issue_approval(
                approval_id="a-naive",
                approver_id="owner",
                task_id="t1",
                actor_id="agent1",
                resource_id="repo1",
                action="merge",
                digest="d",
                expires_at=datetime(2026, 11, 10, 12, 0),  # noqa: DTZ001
                signature="s",
            )

    def test_audit_chain_detects_a_broken_link_and_not_just_a_changed_payload(self):
        self.store.append_audit({"event": "one"})
        self.store.append_audit({"event": "two"})
        self.assertTrue(self.store.verify_audit_chain())
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE audit_events SET previous_hash='deadbeef' WHERE sequence=2")
        self.assertFalse(self.store.verify_audit_chain())


if __name__ == "__main__":
    unittest.main()
