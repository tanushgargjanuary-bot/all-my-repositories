"""Tests for the exhaustive rule checker.

A property checker is only worth what its counterexamples are worth, so these tests
plant broken rules and assert the checker notices. Otherwise the checker could pass
by checking nothing.
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "src"))

import rule_prover  # noqa: E402
from odp_core import promotion as promo  # noqa: E402


class TheRealRulesHoldTests(unittest.TestCase):
    def test_every_property_holds_on_the_real_code(self):
        for name, fn in rule_prover.PROPERTIES.items():
            self.assertEqual(fn(), [], name)

    def test_the_space_is_actually_large(self):
        """A property over three cases proves almost nothing."""
        self.assertGreater(rule_prover.space_size(), 400)


class TheCheckerCanFailTests(unittest.TestCase):
    """Plant a broken rule and prove the checker sees it."""

    def setUp(self):
        self.original = promo.decide_promotion
        self.addCleanup(setattr, promo, "decide_promotion", self.original)

    def test_a_rule_that_always_promotes_is_caught(self):
        promo.decide_promotion = lambda *a, **k: (promo.Decision.PROMOTE, "ok")
        self.assertTrue(rule_prover.promote_implies_all_preconditions())
        self.assertTrue(rule_prover.nothing_unknown_promotes())

    def test_an_empty_allowlist_that_permits_is_caught(self):
        promo.decide_promotion = lambda *a, **k: (promo.Decision.PROMOTE, "ok")
        self.assertTrue(rule_prover.an_empty_allowlist_permits_nothing())

    def test_waiting_on_a_failure_is_caught(self):
        promo.decide_promotion = lambda state, *a, **k: (
            (promo.Decision.WAIT, "later")
            if state.checks is promo.CheckState.FAILURE
            else (promo.Decision.PROMOTE, "ok"))
        self.assertTrue(rule_prover.failure_is_never_a_wait())

    def test_a_silent_decision_is_caught(self):
        promo.decide_promotion = lambda *a, **k: (promo.Decision.REJECT, "")
        self.assertTrue(rule_prover.every_decision_has_a_named_reason())

    def test_nondeterminism_is_caught(self):
        calls = {"n": 0}

        def flaky(*a, **k):
            calls["n"] += 1
            return ((promo.Decision.WAIT, "a") if calls["n"] % 2
                    else (promo.Decision.REJECT, "b"))

        promo.decide_promotion = flaky
        self.assertTrue(rule_prover.promote_is_deterministic())


class StateMachinePropertyTests(unittest.TestCase):
    def test_a_terminal_state_with_an_exit_is_caught(self):
        from odp_core import state_machine as sm
        original = sm._TRANSITIONS[sm.TaskState.SUCCEEDED]
        try:
            sm._TRANSITIONS[sm.TaskState.SUCCEEDED] = frozenset({sm.TaskState.RUNNING})
            self.assertTrue(rule_prover.terminal_states_absorb())
        finally:
            sm._TRANSITIONS[sm.TaskState.SUCCEEDED] = original

    def test_a_state_that_cannot_finish_is_caught(self):
        from odp_core import state_machine as sm
        original = sm._TRANSITIONS[sm.TaskState.QUEUED]
        try:
            sm._TRANSITIONS[sm.TaskState.QUEUED] = frozenset()
            # TERMINAL_STATES is computed at import, so `queued` is still not
            # terminal: the property must flag a state that can never finish.
            self.assertNotIn(sm.TaskState.QUEUED, sm.TERMINAL_STATES)
            self.assertTrue(rule_prover.every_state_can_finish())
        finally:
            sm._TRANSITIONS[sm.TaskState.QUEUED] = original


class CommandTests(unittest.TestCase):
    def test_all_passes_on_the_real_code(self):
        self.assertEqual(rule_prover.main(["all"]), 0)

    def test_list_names_every_property(self):
        self.assertEqual(rule_prover.main(["list"]), 0)

    def test_an_unknown_property_exits_two(self):
        self.assertEqual(rule_prover.main(["property", "nope"]), 2)

    def test_a_single_property_can_be_run(self):
        self.assertEqual(rule_prover.main(["property", "terminal_states_absorb"]), 0)


if __name__ == "__main__":
    unittest.main()
