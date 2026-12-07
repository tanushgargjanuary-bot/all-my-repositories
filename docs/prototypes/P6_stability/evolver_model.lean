/-
P6 — Lean stability proof for the evolution substrate's diff-acceptance loop.

CHECK COMMAND (run first):
    lean --version && lake --version
then:
    lake env lean evolver_model.lean            # needs Mathlib for the real analysis
or, self-contained with core Lean only:
    lean evolver_model.lean

Requires: full Lean 4 toolchain (lean, lake) + Mathlib. All absent on the authoring host
(`command -v lean lake elan` -> nothing; elan.lean-lang.org is unreachable from the sandbox).

WHAT THIS FILE IS
A discrete dynamical-system model of the loop in §5.4: a candidate diff is scored, accepted
if its score exceeds the incumbent's, and the incumbent is replaced. The question for v2.0 is
whether that loop can be proved to converge (no oscillation, no unbounded drift) rather than
merely observed to.

The file is deliberately split:
  * the CORE model (below) needs no Mathlib and states the one theorem that is provable
    from the definitions alone — monotonicity of the accepted score sequence;
  * the CONVERGENCE theorem is left with an explicit `sorry` and a comment describing what a
    real proof needs (a well-founded order and a bounded score lattice). A `sorry` here is an
    INCONCLUSIVE result, never a PASS.
-/

namespace Ultron.Evolver

/-- Score of a candidate diff, as an integer rank (0 .. 100) to keep the model discrete. -/
abbrev Score := Nat

/-- Invariant: scores are clamped to a finite lattice. -/
def bounded (s : Score) : Prop := s ≤ 100

/-- One acceptance step: keep the new score only if it strictly beats the incumbent. -/
def step (incumbent candidate : Score) : Score :=
  if candidate > incumbent then candidate else incumbent

/-- The accepted score never decreases. Provable from the definition alone. -/
theorem step_monotone (i c : Score) : i ≤ step i c := by
  unfold step
  split
  · -- candidate > incumbent, so the result is candidate
    rename_i h
    omega
  · -- otherwise the incumbent is kept
    omega

/-- The loop cannot oscillate: every accepted step is non-decreasing, so a strictly
    decreasing pair of consecutive scores is impossible. -/
theorem no_oscillation (i c : Score) : ¬ (step i c < i) := by
  have h := step_monotone i c
  omega

/-- CONVERGENCE — the actual v2.0 question.

    Statement: from any bounded start, the score sequence stabilises in at most
    (100 - start) accepted steps, because each accepted step increases by ≥ 1 and the
    lattice is finite.

    Proof sketch (what a real proof needs):
      1. each acceptance increases the score by at least 1  (step, candidate > incumbent)
      2. scores are bounded above by 100                     (bounded)
      3. therefore at most 100 - start steps are accepted    (Nat arithmetic)
      4. after the last acceptance, every candidate is ≤ the incumbent, so the state is
         fixed: `step i c = i` for all c.

    Left as `sorry` so this file reports INCONCLUSIVE rather than a false PASS. On a host
    with Lean, replace with the arithmetic proof above (it is a few lines of `omega` plus
    an induction on the remaining budget). The hard part is NOT this lemma — it is arguing
    that the real acceptance rule is this model (the runtime scores come from a learned
    judge, not a Nat rank), which is why the finding for v2.0 is about modelling, not proof.
-/
theorem converges (start : Score) (h : bounded start) :
    ∃ n, n ≤ 100 - start ∧ ∀ c, step^[n] start c = step^[n - 1] start c := by
  sorry

end Ultron.Evolver
