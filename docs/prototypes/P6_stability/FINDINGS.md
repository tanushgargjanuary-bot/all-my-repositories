# P6 — Lean stability proof for the diff-acceptance loop

**Status: NOT RUN — Lean toolchain not installed.** Model written; nothing proved.

| Field | Value |
|---|---|
| Question | Can the §5.4 evolution loop's convergence be machine-checked rather than argued in prose? |
| Verdict | **NOT RUN** |
| Missing dependency | `lean`, `lake`, `elan` — all absent (`command -v lean lake elan` → nothing). `elan.lean-lang.org` is outside this sandbox's allowed hosts. |
| Probe | `evolver_model.lean` — core Lean 4, no Mathlib required for the model |
| Check command | `lean --version && lake --version` |

## Why NOT RUN

Same missing dependency as P2. No Lean, no proof. Python cannot substitute: the deliverable
is a machine-checked term, not a numeric result, and a simulation of the loop would be a
different claim entirely (and a weaker one — simulations of monotone integer sequences
converge by construction, so they would prove nothing about the real system).

## What the model says

`evolver_model.lean` models the acceptance rule as
`step incumbent candidate = if candidate > incumbent then candidate else incumbent` over a
bounded `Nat` score, then states three theorems:

* **`step_monotone`** — the accepted score never decreases. Provable from the definition
  alone with `omega`; this is the one theorem expected to close on the first build.
* **`no_oscillation`** — a strictly decreasing accepted step is impossible. A corollary of the
  first.
* **`converges`** — the sequence stabilises within `100 - start` accepted steps, because each
  acceptance rises by ≥ 1 on a finite lattice. **Left as `sorry`** so the file reports
  INCONCLUSIVE rather than a false PASS.

The proof sketch is in the file, and the arithmetic part is short. The honest difficulty is
not the lemma — it is step 3 of the sketch: **arguing that the real acceptance rule *is* this
model.** Runtime scores come from a learned judge, not a `Nat` rank; a monotone integer model
proves something about the model, which is the classic vacuity trap that §5.5's Gate 1b exists
to catch on the policy side. That is the finding worth carrying to v2.0:

**A convergence proof about a toy acceptance rule buys nothing unless the rule is shown to be
a refinement of the real one. The modelling step, not the proving step, is the work.**

## What a real v2.0 theorem would need

1. Scores as a partial order (not a total `Nat` order), since diffs can be incomparable.
2. A well-founded measure that decreases on *rejection* as well as acceptance, otherwise the
   loop can reject forever without converging to a decision.
3. An explicit modelling obligation — a statement of the form "the Rust acceptance function
   refines `step`", which is itself unprovable without extracting or mirroring the Rust code.

Item 3 is why this is a v2.0 research item, not a v1.4.2 task. Nothing here blocks
`TASKS/001`.

## Non-findings

No claim that Lean can formalise the real loop, no claim about proof time, no claim about
whether `omega` closes `step_monotone` on the target's Lean version (it should — the file uses
only linear Nat arithmetic — but that is untested here).
