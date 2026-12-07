import unittest
from datetime import datetime, timedelta, timezone
from dataclasses import replace

from odp_core.config import Settings
from odp_core.errors import ConfigurationError, PolicyDenied
from odp_core.models import Action, ActionRequest, Actor, Approval, DataClass, Resource, TaskGrant
from odp_core.policy import PolicyEngine
from odp_core.audit import Authorizer, InMemoryAuditSink

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


# The owner delegated merge/deploy/permission changes on 2026-12-05 (ADR 0009).
# Repository deletion is Owner-reserved, so it exercises the approval path.
RESERVED = Action.DELETE_RESOURCE


def setup_engine(actions=None, classes=None):
    grant = TaskGrant(
        task_id="task-1", actor_id="agent-1",
        resource_ids=frozenset({"repo-1"}),
        actions=frozenset(actions or {Action.READ_METADATA, Action.CREATE_BRANCH, RESERVED}),
        allowed_data_classes=frozenset(classes or {DataClass.PUBLIC, DataClass.INTERNAL}),
        expires_at=NOW + timedelta(minutes=10), max_cost_units=100,
    )
    return PolicyEngine({"task-1": grant}, frozenset({"owner-1"}))


def request(action=Action.READ_METADATA, approval=None, digest="", cost=0):
    return ActionRequest(
        task_id="task-1", actor=Actor("agent-1", "agent"),
        resource=Resource("repo-1", "github", DataClass.PUBLIC),
        action=action, request_digest=digest, cost_units=cost, approval=approval,
    )


class PolicyTests(unittest.TestCase):
    def test_allowlisted_read_is_allowed(self):
        self.assertTrue(setup_engine().evaluate(request(), NOW).allowed)

    def test_missing_grant_denied(self):
        self.assertEqual(PolicyEngine().evaluate(request(), NOW).reason_code, "grant_missing")

    def test_unlisted_resource_denied(self):
        r = replace(request(), resource=Resource("repo-2", "github", DataClass.PUBLIC))
        self.assertEqual(setup_engine().evaluate(r, NOW).reason_code, "resource_not_allowed")

    def test_unlisted_action_denied(self):
        self.assertEqual(setup_engine(actions={Action.READ_METADATA}).evaluate(
            request(Action.DELETE_RESOURCE), NOW).reason_code, "action_not_allowed")

    def test_expired_grant_denied(self):
        engine = setup_engine()
        engine._grants["task-1"] = replace(engine._grants["task-1"], expires_at=NOW)
        self.assertEqual(engine.evaluate(request(), NOW).reason_code, "grant_expired")

    def test_actor_mismatch_denied(self):
        r = replace(request(), actor=Actor("other-agent", "agent"))
        self.assertEqual(setup_engine().evaluate(r, NOW).reason_code, "actor_mismatch")

    def test_inactive_actor_denied(self):
        r = replace(request(), actor=Actor("agent-1", "agent", active=False))
        self.assertEqual(setup_engine().evaluate(r, NOW).reason_code, "actor_inactive")

    def test_restricted_data_denied(self):
        r = replace(request(), resource=Resource("repo-1", "github", DataClass.RESTRICTED))
        self.assertEqual(setup_engine().evaluate(r, NOW).reason_code, "restricted_data")

    def test_sensitive_write_requires_approval(self):
        d = setup_engine().evaluate(request(RESERVED), NOW)
        self.assertFalse(d.allowed)
        self.assertTrue(d.approval_required)
        self.assertEqual(d.reason_code, "approval_required")

    def test_exact_approval_allows_once(self):
        approval = Approval("approval-1", "owner-1", "task-1", "agent-1", "repo-1",
                            RESERVED, "sha256:exact-diff", NOW + timedelta(minutes=2))
        engine = setup_engine()
        r = request(RESERVED, approval, "sha256:exact-diff")
        self.assertTrue(engine.evaluate(r, NOW).allowed)
        self.assertEqual(engine.evaluate(r, NOW).reason_code, "approval_replayed")

    def test_wrong_digest_denied(self):
        approval = Approval("approval-2", "owner-1", "task-1", "agent-1", "repo-1",
                            RESERVED, "sha256:approved-diff", NOW + timedelta(minutes=2))
        d = setup_engine().evaluate(request(RESERVED, approval, "sha256:changed-diff"), NOW)
        self.assertEqual(d.reason_code, "approval_mismatch")

    def test_untrusted_approver_denied(self):
        approval = Approval("approval-3", "agent-1", "task-1", "agent-1", "repo-1",
                            RESERVED, "sha256:x", NOW + timedelta(minutes=2))
        d = setup_engine().evaluate(request(RESERVED, approval, "sha256:x"), NOW)
        self.assertEqual(d.reason_code, "approver_untrusted")

    def test_expired_approval_denied(self):
        approval = Approval("approval-4", "owner-1", "task-1", "agent-1", "repo-1",
                            RESERVED, "sha256:x", NOW)
        d = setup_engine().evaluate(request(RESERVED, approval, "sha256:x"), NOW)
        self.assertEqual(d.reason_code, "approval_expired")

    def test_owner_delegated_actions_run_without_fresh_approval(self):
        # Owner decision 2026-12-05: merging, deployment and permission
        # changes no longer need a per-request approval. The grant must still
        # list the action and resource.
        for delegated in (Action.MERGE, Action.DEPLOY_PRODUCTION,
                          Action.CHANGE_PERMISSIONS, Action.CHANGE_SECURITY_SETTINGS,
                          Action.CREATE_BRANCH, Action.CREATE_PULL_REQUEST):
            with self.subTest(action=delegated):
                d = setup_engine(actions={delegated}).evaluate(request(delegated), NOW)
                self.assertTrue(d.allowed, d.reason_code)

    def test_repository_deletion_remains_owner_reserved(self):
        # Even with a grant that names it, deletion needs explicit approval.
        d = setup_engine().evaluate(request(Action.DELETE_RESOURCE), NOW)
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason_code, "approval_required")

    def test_naive_evaluation_clock_denied(self):
        d = setup_engine().evaluate(request(), datetime(2026, 11, 10, 12, 0))
        self.assertEqual(d.reason_code, "invalid_clock")

    def test_cost_limit_enforced(self):
        self.assertEqual(setup_engine().evaluate(request(cost=101), NOW).reason_code,
                         "cost_limit_exceeded")

    def test_negative_cost_denied(self):
        self.assertEqual(setup_engine().evaluate(request(cost=-1), NOW).reason_code,
                         "invalid_cost")

    def test_authorizer_audits_denial(self):
        sink = InMemoryAuditSink()
        authorizer = Authorizer(setup_engine(), sink)
        with self.assertRaises(PolicyDenied):
            authorizer.authorize(request(RESERVED), NOW)
        self.assertEqual(len(sink.events), 1)
        self.assertFalse(sink.events[0].allowed)
        self.assertEqual(sink.events[0].reason_code, "approval_required")

    def test_authorizer_audits_success(self):
        sink = InMemoryAuditSink()
        Authorizer(setup_engine(), sink).authorize(request(), NOW)
        self.assertEqual(len(sink.events), 1)
        self.assertTrue(sink.events[0].allowed)

    def test_require_raises_on_denial(self):
        with self.assertRaises(PolicyDenied):
            setup_engine().require(request(RESERVED), NOW)


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        s = Settings.from_env({})
        self.assertEqual(s.environment, "development")
        self.assertEqual(s.max_task_seconds, 300)

    def test_invalid_environment_rejected(self):
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"ODP_ENV": "production-ish"})

    def test_invalid_log_level_rejected(self):
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"ODP_LOG_LEVEL": "TRACE"})

    def test_non_integer_limits_rejected(self):
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"ODP_MAX_TASK_SECONDS": "many"})

    def test_out_of_range_limits_rejected(self):
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"ODP_MAX_TASK_COST_UNITS": "0"})


if __name__ == "__main__":
    unittest.main()
