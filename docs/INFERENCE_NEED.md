# System-level inference for Ultron — definition of "need" first

Date: 2026-12-27 · Origin: user's ChatGPT conversation "Formal Logic to
Code" (2026-12-27), clarified by the user in that chat.

## The question, in the user's clarified form

Not "compile LLM tokens to machine code" (the user explicitly rejected
that framing in the chat). The actual proposal:

> Give the local machine a predeterministic inference layer — formal
> logic over typed representations — so the CPU-side system can
> *generate inference itself* over what it senses and knows, instead of
> depending on an LLM for every decision. Use LLMs/SLMs as backup
> ("they could help massively now"), invoked only when **needed** —
> and define that need first.

Two of the user's chat observations frame the design: inference should
be *efficient* (the SAT / first-order-validity worry), and the goal is
that *SLM speed matters less and less* because the neural model only
parses/proposes while the symbolic layer does the reasoning cheaply.

## Short answer

Yes — in the bounded, honest form. Ultron already contains most of the
substrate: finite decision tables proven exhaustively
(`tools/rule_prover.py`), two Lean-proved policy invariants
(`lean/CedarModel.lean`) with an exhaustive Python mirror, deterministic
decision ladders (`emergencies.evaluate`, the local-fallback planner),
and typed system signals (health checks, discovery, policy verdicts).
What is missing is (a) a general forward-chaining inference engine over
typed facts with proof traces, and (b) the need policy that decides —
deterministically, with a receipt — when the symbolic layer is
sufficient and when to back up to SLM/LLM/human. This batch builds
both. The unbounded form ("understands text like a human with no neural
model at all") is not claimed: open-ended language parsing remains the
neural model's job, which is exactly the hybrid the chat converged on.

## Definition of NEED (the contract)

**Need is a property of (goal, knowledge state, stakes tier, budget) —
never of the question's surface form.** It is computed by the symbolic
layer itself, from measurable predicates, and every assessment emits a
receipt (verdict, confidence, required confidence, reasons, route).

Stakes tiers reuse the proto `EffectCommitment.effectuation_tier`
(`T0`…`T4`). Required confidence by tier:

| Tier | Required confidence | Meaning |
|------|--------------------|---------|
| T0 | 0.50 | purely informational / read-only |
| T1 | 0.70 | minor, easily reversible effect |
| T2 | 0.85 | consequential but reversible with effort |
| T3 | 0.95 | hard to reverse, or externally visible |
| T4 | 1.00 | irreversible / safety-bearing — only deterministic evidence qualifies |

Need predicates (evaluated in this precedence order):

1. **Contradiction** — the engine derives both `goal` and `not goal`.
   The choice between them is consequential and must never be silent.
   → route: **human_required**.
2. **Ambiguity** — two or more competing conclusions whose confidence
   margin is < 0.15. At T2+ the choice is consequential → **human**;
   below T2 a proposer may rank → **llm_backup**.
3. **Coverage gap / novelty** — the goal is *unknown*: no proof and no
   refutation derivable from current facts+rules (including unseen
   predicates/entities). Proposers exist for exactly this →
   **llm_backup**, except at T4 → **human_required** (an LLM may inform
   the human, but must not decide at T4).
4. **Insufficient confidence** — proved/refuted, but weakest-link
   confidence < required(tier). Corroboration may raise it →
   **llm_backup** below T3; at T3+ → **human_required**.
5. **Otherwise sufficient** — proved or refuted at required confidence
   → **symbolic_sufficient**: no neural call. This is the normal path
   for system-level facts (health, policy, budgets), which is the
   point: the machine reasons over its own senses without tokens.

Hard rules: the LLM/SLM **proposes** (interpretations, candidate facts,
candidate rules, repairs); the symbolic layer **disposes** (validates
against rules, types, provenance). LLM-proposed knowledge enters as
*candidate* only and is promoted by validation, corroboration, or
human approval — never by the proposer's say-so. Solver counterexamples
feed back to the proposer for a bounded number of repair rounds
(the Logic-LM pattern named in the chat); exhausting the rounds is
itself a need predicate → human.

## Architecture ("system-level powers")

| Layer | Role | Ultron today |
|-------|------|--------------|
| L0 Senses | System signals → typed `Fact`s (predicate, args, provenance, confidence): health checks, emergencies, discovery, policy verdicts, measured costs | exists (health_check, emergencies, model_discovery, PolicyGate) |
| L1 Symbolic engine | Forward chaining over Horn rules (decidable fragment); proof traces; verdicts proved/refuted/unknown/conflicted; bounded rounds/steps/facts | **this batch**: `ultron_workers/inference.py` |
| L2 SLM parser | NL → candidate typed facts/interpretations *with alternatives + confidence*; never authoritative | Jarvis local-model path (existing) |
| L3 LLM backup | Invoked only on need: propose knowledge, rank ambiguity, repair failed proofs, corroborate thin evidence | Jarvis cloud providers (existing); gating is **this batch** |
| Human decider | Consequential ambiguity/contradiction/T4 — receives the proof trace + alternatives, not a bare question | ConfirmBanner/receipts (existing surfaces) |

Feedback loop: engine failure returns a structured counterexample
(goal unknown *because* these premises are missing; derivation blocked
*by* this conflict) to the proposer; accepted knowledge keeps a
provenance chain (proposer → validator → corroborations), reusing the
belief-provenance pattern from the fractal SYS6 list.

## Why this is efficient (the user's SAT/FOL question)

General propositional SAT is NP-complete and first-order validity is
undecidable — correct, and deliberately avoided. The engine runs a
**Horn/Datalog-style fragment**: no disjunction in rule heads, bounded
join steps, hard caps on rounds/facts/derivations. Inference over
ground facts with variable-headed Horn rules terminates and is
polynomial in the fact/rule counts for fixed rule bodies. This repo
already trusts the same trade: `rule_prover.py` proves its finite
decision tables by exhaustive enumeration rather than invoking a
general prover, and the Lean model covers the two invariants that need
real proof. Downstream of parsing, the engine manipulates *predicates
and facts — concept-like units — never tokens*; and because L0 facts
are cached measurements, most system-level decisions never touch a
neural model at all, which is how SLM speed stops being the bottleneck.

## Honest limits

- The parser (L2) is the weak link: ambiguous or novel language can
  still be misread. The design contains that risk (alternatives +
  confidence + symbolic validation), it does not eliminate it.
- Confidence propagation (weakest-link minimum) is a documented
  heuristic until outcome-calibrated (the metacog Ledger records
  prediction outcomes — calibration is future work, SYS5 territory).
- "Understands like a human" is not claimed anywhere here. What is
  claimed: predeterministic, offline, inspectable inference over
  formalised system facts and validated knowledge, with principled
  escalation — which is the user's clarified goal.

## This batch

1. `python/ultron_workers/inference.py` — Fact/Rule/engine with proof
   traces, four verdicts, step/fact/round budgets, honest truncation;
   `assess_need()` implementing the contract above; `explain()` proof
   rendering (the receipt a human decider reads).
2. `python/ultron_workers/tests/test_inference.py` — derivation +
   trace, unknown/conflict verdicts, weakest-link confidence, budget
   truncation, every row of the need decision table, and an
   end-to-end sensor-fact scenario (health facts → degraded →
   symbolic_sufficient with no neural call).
3. Wiring: CI workers pattern; Jarvis delta patch regenerated
   (fresh-clone verified). Scored against
   `docs/PERFECT_IMPLEMENTATION.md` in the verdict section below.


## Verdict (2026-12-27, this batch)

Scored against `docs/PERFECT_IMPLEMENTATION.md`: engine **20/20**, need
policy **19/20** (C1: tier confidence thresholds are stipulated
constants, documented as such — the predicates themselves are
measurable), this definition doc **19/20** (C6: prose gated by the
suites below, not unit-tested). All ≥18 with no zero → perfect under
that definition. Critique rounds actually run: an ambiguity-modelling
flaw (confidence-only variants of one fact are not distinct rival
conclusions — the engine now requires same-predicate distinct
propositions), plus a code-cleanliness fix; both re-gated green.

Evidence on the final tree: Hub root suite **638 OK (skipped=7)**;
workers **223 OK (skipped=1)** incl. 17 new inference tests; Ruff clean
over the CI scope; vacuity scan 0 findings / 74 files; invariant map
all-mapped; secret gate clean over 1,486 files. Jarvis fresh clone at
`1d49117` + regenerated patch (35 files, +3,943/−155): clean apply,
`fast_verify` PASS 12/12 (434 files parsed), workers 223 OK
(skipped=1), hunter quick PASS 43,396/0. CI gains the `test_inference`
pattern.

Next steps, in order: (1) L2 parser producing candidate facts with
alternatives+confidence into this engine (Track A); (2) confidence
calibration from Ledger outcomes replacing the weakest-link heuristic
where data exists; (3) counterexample feedback wiring into the Jarvis
planner (repair rounds capped, exhaustion → human per the contract).


## Hardening (post-audit addendum, 2026-12-27)

After `docs/REGRESSION_AUDIT.md`, four objective-hardening pieces were
added without removing or re-scoping the feature:

1. **Tier provenance (audit R1).** `parse_tier_label()` accepts only
   `T0`-`T4`/`0`-`4`/int and raises on anything else (fail-closed, no
   default tier). `assess_need_for_tier_label()` takes the tier from an
   effectuation-tier label the caller must derive from the effect/policy
   layer — misuse now requires actively forging a label, and garbled
   labels are loud errors instead of silent T0s.
2. **Calibration bridge (audit R2).** `apply_calibration()` maps stated
   confidence through measured reliability buckets — including the
   Jarvis ledger's own `{range, was_right}` buckets — and `assess_need`
   accepts `calibration_bins`, recording `raw_confidence` and
   `calibrated_confidence` on the receipt. A proved goal stated at 0.9
   whose measured base rate is 0.6 now correctly demotes from
   T2-sufficient to llm_backup (pinned by test). Calibration applies at
   assessment time; per-fact propagation is still weakest-link.
3. **Escalation meter.** `summarize_needs()` aggregates assessments into
   route/verdict/tier tallies and llm/human rates — the friction/spend
   signal to read (e.g. in shadow mode) before any runtime wiring.
4. **Permanent adversarial tests.** The audit's seeded fuzz (determinism,
   proof validity, weakest-link confidences) now lives in the test
   suite, and the deep-chain regression bound tightened to the measured
   step count with ~2x headroom (22,802 examinations at 150 hops; the
   naive algorithm needed ~1.7M).
