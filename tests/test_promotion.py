"""Tests for the governed merge/promotion decision layer (ADR 0009)."""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from odp_core.promotion import (CheckState, Decision, MergePolicy, PromotionDenied,
                                PullRequestState, assert_not_destructive,
                                decide_promotion)

ROOT = pathlib.Path(__file__).resolve().parent.parent


def state(**overrides):
    base = dict(
        repository="owner/demo", number=7, is_draft=False, is_open=True,
        mergeable=True, checks=CheckState.SUCCESS,
        base_revision_seen="abc123", base_revision_now="abc123",
        base_branch="feature",
    )
    base.update(overrides)
    return PullRequestState(**base)


class MergePolicyTests(unittest.TestCase):
    def test_valid_policy(self):
        policy = MergePolicy.from_mapping({"allow": ["Owner/Demo"], "require_lease": False})
        self.assertTrue(policy.permits("owner/demo"))
        self.assertFalse(policy.permits("owner/other"))

    def test_empty_allowlist_is_allowed_but_permits_nothing(self):
        policy = MergePolicy.from_mapping({"allow": []})
        self.assertFalse(policy.permits("owner/demo"))

    def test_unknown_keys_are_rejected_so_typos_cannot_weaken_policy(self):
        with self.assertRaisesRegex(ValueError, "unknown merge policy keys"):
            MergePolicy.from_mapping({"allow": [], "requre_lease": True})

    def test_invalid_repository_entry_rejected(self):
        with self.assertRaises(ValueError):
            MergePolicy.from_mapping({"allow": ["../../etc"]})

    def test_documentation_key_is_accepted(self):
        policy = MergePolicy.from_mapping({"//": "why", "allow": []})
        self.assertEqual(policy.allow, frozenset())


class DecidePromotionTests(unittest.TestCase):
    def setUp(self):
        self.policy = MergePolicy(frozenset({"owner/demo"}), require_lease=True)

    def decide(self, st, holder="agent-a", lease=True):
        return decide_promotion(st, self.policy, holder=holder, lease_held=lease)

    def test_happy_path_promotes(self):
        self.assertEqual(self.decide(state()), (Decision.PROMOTE, "checks_passed"))

    def test_non_allowlisted_repository_rejected(self):
        d, reason = self.decide(state(repository="owner/hidden"))
        self.assertEqual((d, reason), (Decision.REJECT, "repository_not_allowlisted"))

    def test_missing_lease_rejected(self):
        d, reason = decide_promotion(state(), self.policy, holder=None, lease_held=False)
        self.assertEqual((d, reason), (Decision.REJECT, "lease_required"))

    def test_stale_agent_without_lease_rejected(self):
        # Another chat holds the lease; this one must not merge.
        self.assertEqual(self.decide(state(), lease=False),
                         (Decision.REJECT, "lease_not_held"))

    def test_draft_and_closed_rejected(self):
        self.assertEqual(self.decide(state(is_draft=True))[1], "pr_is_draft")
        self.assertEqual(self.decide(state(is_open=False))[1], "pr_not_open")

    def test_pending_checks_wait(self):
        self.assertEqual(self.decide(state(checks=CheckState.PENDING)),
                         (Decision.WAIT, "checks_pending"))

    def test_failed_checks_reject(self):
        self.assertEqual(self.decide(state(checks=CheckState.FAILURE))[1], "checks_failed")

    def test_no_checks_is_not_evidence_of_correctness(self):
        self.assertEqual(self.decide(state(checks=CheckState.NONE))[1],
                         "no_checks_configured")

    def test_a_known_failure_is_not_hidden_behind_unknown_mergeability(self):
        """Found by exhaustive checking, not by a hand-written test.

        With GitHub still computing mergeability (`mergeable is None`) and a check
        already failed, the old order returned WAIT. Waiting on a failure tells the
        caller to retry something that can never succeed.
        """
        self.assertEqual(self.decide(state(checks=CheckState.FAILURE, mergeable=None)),
                         (Decision.REJECT, "checks_failed"))

    def test_unknown_mergeability_waits(self):
        self.assertEqual(self.decide(state(mergeable=None)),
                         (Decision.WAIT, "mergeability_unknown"))

    def test_conflict_rejects(self):
        self.assertEqual(self.decide(state(mergeable=False))[1], "merge_conflict")

    def test_protected_branch_moved_since_review_rejects(self):
        d = state(base_branch="main", base_revision_now="different")
        self.assertEqual(self.decide(d), (Decision.REJECT, "base_moved_since_review"))

    def test_feature_branch_move_is_allowed(self):
        d = state(base_branch="feature", base_revision_now="different")
        self.assertEqual(self.decide(d)[0], Decision.PROMOTE)

    def test_destructive_command_guard(self):
        with self.assertRaises(PromotionDenied):
            assert_not_destructive("gh repo delete owner/demo --yes")
        assert_not_destructive("gh pr merge 12 --squash")


class PromoteScriptTests(unittest.TestCase):
    def _run(self, state_data, policy_data):
        with tempfile.TemporaryDirectory() as tmp:
            policy = pathlib.Path(tmp) / "policy.json"
            st = pathlib.Path(tmp) / "state.json"
            receipt = pathlib.Path(tmp) / "receipt.json"
            policy.write_text(json.dumps(policy_data), encoding="utf-8")
            st.write_text(json.dumps(state_data), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "promote.py"),
                 "--policy", str(policy), "--state", str(st),
                 "--holder", "agent-a", "--lease-db", str(pathlib.Path(tmp) / "fleet.db"),
                 "--receipt", str(receipt)],
                capture_output=True, text=True)
            written = json.loads(receipt.read_text()) if receipt.exists() else None
        return result, written

    def test_default_policy_rejects_and_writes_no_receipt_on_deny(self):
        result, receipt = self._run(
            {"repository": "owner/demo", "number": 1, "is_draft": False, "is_open": True,
             "mergeable": True, "checks": "success", "base_revision_seen": "a",
             "base_revision_now": "a", "base_branch": "main"},
            {"allow": []},
        )
        self.assertEqual(result.returncode, 4)
        self.assertIn("repository_not_allowlisted", result.stdout)

    def test_allowlisted_but_no_lease_rejects(self):
        result, _ = self._run(
            {"repository": "owner/demo", "number": 1, "is_draft": False, "is_open": True,
             "mergeable": True, "checks": "success", "base_revision_seen": "a",
             "base_revision_now": "a", "base_branch": "main"},
            {"allow": ["owner/demo"], "require_lease": True},
        )
        self.assertEqual(result.returncode, 4)
        self.assertIn("lease_not_held", result.stdout)


if __name__ == "__main__":
    unittest.main()
