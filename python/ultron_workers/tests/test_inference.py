"""Symbolic inference engine + need policy (docs/INFERENCE_NEED.md).

Pins: chained derivation with proof traces, variable-binding consistency,
the four verdicts, weakest-link confidence, explicit-negation semantics
(no negation-as-failure surprises), budget truncation honesty, and every
row of the assess_need decision table (contradiction / ambiguity /
coverage gap / thin confidence / sufficient, across tiers).
"""

from __future__ import annotations

import unittest

from ultron_workers.inference import (
    Fact,
    InferenceEngine,
    Rule,
    assess_need,
    atom,
    explain,
)


def _chain_engine(**budgets) -> InferenceEngine:
    rules = [
        Rule("link-to-connected", "connected", ("$w",),
             body=(atom("link_up", "$w"),)),
        Rule("connected-to-online", "online", ("$w",),
             body=(atom("connected", "$w"), atom("service_ok", "$w"))),
    ]
    return InferenceEngine(rules, **budgets)


def _chain_facts() -> list[Fact]:
    return [
        Fact("link_up", ("wan",), source="sensor:link"),
        Fact("service_ok", ("wan",), source="sensor:probe"),
    ]


class DerivationTests(unittest.TestCase):
    def test_chained_derivation_with_proof_trace(self) -> None:
        result = _chain_engine().infer(_chain_facts())
        self.assertEqual(result.verdict("online", ("wan",)), "proved")
        self.assertFalse(result.truncated)
        step = result.proofs[result.find("online", ("wan",)).key]
        self.assertEqual(step.rule_name, "connected-to-online")
        antecedent_labels = {fact.label() for fact in step.antecedents}
        self.assertIn("connected(wan)", antecedent_labels)
        text = explain(result, "online", ("wan",))
        self.assertIn("connected-to-online", text)
        self.assertIn("link_up(wan)", text)
        self.assertIn("sensor:link", text)

    def test_unknown_goal_stays_unknown(self) -> None:
        result = _chain_engine().infer(_chain_facts())
        self.assertEqual(result.verdict("online", ("lan",)), "unknown")
        self.assertEqual(result.verdict("teleport", ("wan",)), "unknown")
        self.assertIsNone(result.confidence_of("online", ("lan",)))

    def test_variable_binding_consistency(self) -> None:
        engine = InferenceEngine([
            Rule("grandparent", "grandparent", ("$x", "$z"),
                 body=(atom("parent", "$x", "$y"), atom("parent", "$y", "$z"))),
        ])
        facts = [Fact("parent", ("a", "b")), Fact("parent", ("b", "c")),
                 Fact("parent", ("a", "c"))]
        result = engine.infer(facts)
        self.assertEqual(result.verdict("grandparent", ("a", "c")), "proved")
        self.assertEqual(result.verdict("grandparent", ("a", "a")), "unknown")

    def test_weakest_link_confidence(self) -> None:
        facts = [Fact("link_up", ("wan",), confidence=0.6),
                 Fact("service_ok", ("wan",), confidence=0.95)]
        result = _chain_engine().infer(facts)
        self.assertEqual(result.confidence_of("online", ("wan",)), 0.6)

    def test_explicit_negation_and_conflict(self) -> None:
        engine = InferenceEngine([
            Rule("ready-from-checks", "ready", ("$x",),
                 body=(atom("checks_pass", "$x"),)),
            Rule("blocked-from-risk", "ready", ("$x",), head_negated=True,
                 body=(atom("risk_flag", "$x"),)),
            Rule("halted-from-not-ready", "halted", ("$x",),
                 body=(atom("ready", "$x", negated=True),)),
        ])
        facts = [Fact("checks_pass", ("job",)), Fact("risk_flag", ("job",))]
        result = engine.infer(facts)
        self.assertEqual(result.verdict("ready", ("job",)), "conflicted")
        self.assertEqual(result.verdict("halted", ("job",)), "proved")
        self.assertEqual(len(result.conflicts), 1)

    def test_no_negation_as_failure(self) -> None:
        # Absence of a negated fact must NOT satisfy a negated body atom:
        # unknown stays unknown, never silently false.
        engine = InferenceEngine([
            Rule("halted", "halted", ("$x",), body=(atom("ready", "$x", negated=True),)),
        ])
        result = engine.infer([Fact("checks_pass", ("job",))])
        self.assertEqual(result.verdict("halted", ("job",)), "unknown")

    def test_axiom_rule_and_duplicate_seed_confidence(self) -> None:
        engine = InferenceEngine([Rule("always-on", "service_up")])
        facts = [Fact("link_up", ("wan",), confidence=0.4),
                 Fact("link_up", ("wan",), confidence=0.9)]
        result = engine.infer(facts)
        self.assertEqual(result.verdict("service_up"), "proved")
        self.assertEqual(result.confidence_of("link_up", ("wan",)), 0.9)

    def test_step_budget_truncates_honestly(self) -> None:
        engine = InferenceEngine(
            [Rule("p-to-q", "q", ("$x",), body=(atom("p", "$x"),))],
            max_steps=2)
        facts = [Fact("p", (f"n{i}",)) for i in range(30)]
        result = engine.infer(facts)
        self.assertTrue(result.truncated)
        self.assertGreater(result.steps_used, 2)

    def test_deep_chain_completes_within_budget(self) -> None:
        # Regression (regressive audit): naive fixpoint re-derivation made
        # a 400-hop chain take 18.5 s. Semi-naive evaluation must complete
        # deep chains with a small step count.
        engine = InferenceEngine([
            Rule("step", "reach", ("$y",),
                 body=(atom("edge", "$x", "$y"), atom("reach", "$x"))),
            Rule("base", "reach", ("$x",), body=(atom("start", "$x"),)),
        ], max_rounds=500)
        facts = [Fact("start", ("n0",))] + [
            Fact("edge", (f"n{i}", f"n{i + 1}")) for i in range(150)]
        result = engine.infer(facts)
        self.assertEqual(result.verdict("reach", ("n150",)), "proved")
        self.assertFalse(result.truncated)
        self.assertLess(result.steps_used, 100_000)

    def test_truncated_unknown_reason_names_truncation(self) -> None:
        engine = InferenceEngine(
            [Rule("c", "connected", ("$w",), body=(atom("link_up", "$w"),))],
            max_steps=0)
        result = engine.infer([Fact("link_up", ("wan",))])
        self.assertTrue(result.truncated)
        need = assess_need(result, "connected", ("wan",), tier=1)
        self.assertEqual(need.route, "llm_backup")
        self.assertIn("truncated", need.reasons[0])

    def test_validation_guards(self) -> None:
        with self.assertRaises(ValueError):
            Fact("p", confidence=1.5)
        with self.assertRaises(ValueError):
            InferenceEngine([Rule("dup", "a"), Rule("dup", "b")])
        with self.assertRaises(ValueError):
            Fact("")


class NeedPolicyTests(unittest.TestCase):
    def test_sensor_facts_are_symbolically_sufficient(self) -> None:
        # The headline case: system senses -> inference, no neural call.
        engine = InferenceEngine([
            Rule("fail-to-degraded", "degraded", (),
                 body=(atom("check_result", "$check", "fail"),)),
        ])
        facts = [
            Fact("check_result", ("disk_space", "fail"), source="sensor:health"),
            Fact("check_result", ("memory_available", "pass"), source="sensor:health"),
        ]
        result = engine.infer(facts)
        self.assertEqual(result.verdict("degraded"), "proved")
        need = assess_need(result, "degraded", tier=1)
        self.assertFalse(need.needed)
        self.assertEqual(need.route, "symbolic_sufficient")

    def test_pi_contradiction_goes_to_human(self) -> None:
        engine = InferenceEngine([
            Rule("yes", "ready", ("$x",), body=(atom("a", "$x"),)),
            Rule("no", "ready", ("$x",), head_negated=True, body=(atom("b", "$x"),)),
        ])
        result = engine.infer([Fact("a", ("j",)), Fact("b", ("j",))])
        need = assess_need(result, "ready", ("j",), tier=0)
        self.assertTrue(need.needed)
        self.assertEqual(need.route, "human_required")
        self.assertIn("contradiction", need.reasons[0])

    def test_coverage_gap_routes_by_tier(self) -> None:
        result = _chain_engine().infer(_chain_facts())
        low = assess_need(result, "online", ("satellite",), tier=1)
        self.assertEqual((low.needed, low.route), (True, "llm_backup"))
        top = assess_need(result, "online", ("satellite",), tier=4)
        self.assertEqual((top.needed, top.route), (True, "human_required"))

    def test_thin_confidence_routes_by_tier(self) -> None:
        facts = [Fact("link_up", ("wan",), confidence=0.6),
                 Fact("service_ok", ("wan",), confidence=0.9)]
        result = _chain_engine().infer(facts)
        mid = assess_need(result, "online", ("wan",), tier=2)   # needs 0.85
        self.assertEqual((mid.needed, mid.route), (True, "llm_backup"))
        high = assess_need(result, "online", ("wan",), tier=3)  # needs 0.95
        self.assertEqual((high.needed, high.route), (True, "human_required"))

    def test_refuted_at_full_confidence_is_sufficient(self) -> None:
        engine = InferenceEngine([
            Rule("blocked", "ready", ("$x",), head_negated=True,
                 body=(atom("risk", "$x"),)),
        ])
        result = engine.infer([Fact("risk", ("j",))])
        need = assess_need(result, "ready", ("j",), tier=2)
        self.assertEqual(need.verdict, "refuted")
        self.assertFalse(need.needed)
        self.assertEqual(need.route, "symbolic_sufficient")

    def test_ambiguity_margin_and_tier(self) -> None:
        facts = [Fact("link_up", ("wan",)), Fact("service_ok", ("wan",))]
        result = _chain_engine().infer(facts)
        rivals = (Fact("route", ("via_wan",), confidence=0.80),
                  Fact("route", ("via_lan",), confidence=0.75))
        elsewhere = assess_need(result, "route", ("via_wan",), tier=2,
                                alternatives=rivals)
        self.assertEqual(elsewhere.route, "human_required")
        low_tier = assess_need(result, "route", ("via_wan",), tier=1,
                               alternatives=rivals)
        self.assertEqual(low_tier.route, "llm_backup")
        # A clear margin disarms the ambiguity branch (falls to coverage).
        clear_margin = assess_need(result, "route", ("via_wan",), tier=2,
                                   alternatives=rivals, ambiguity_margin=0.5)
        self.assertEqual(clear_margin.route, "llm_backup")
        self.assertEqual(clear_margin.verdict, "unknown")
        # Rivals about a different predicate never trigger ambiguity here.
        unrelated = assess_need(result, "online", ("wan",), tier=2,
                                alternatives=rivals)
        self.assertEqual(unrelated.route, "symbolic_sufficient")

    def test_tier_validation(self) -> None:
        result = _chain_engine().infer(_chain_facts())
        for bad in (5, -1, True, "high"):
            with self.assertRaises(ValueError, msg=f"tier={bad!r}"):
                assess_need(result, "online", ("wan",), tier=bad)  # type: ignore[arg-type]

    def test_receipt_shape(self) -> None:
        result = _chain_engine().infer(_chain_facts())
        payload = assess_need(result, "online", ("wan",), tier=1).to_dict()
        self.assertEqual(set(payload), {"needed", "route", "reasons", "verdict",
                                        "confidence", "required_confidence", "tier"})
        self.assertEqual(payload["confidence"], 1.0)
        self.assertEqual(payload["required_confidence"], 0.7)


if __name__ == "__main__":
    unittest.main()
