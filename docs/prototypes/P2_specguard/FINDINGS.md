# P2 — SpecGuard Gate 0: formal conflict check between intent and falsification test

**Status: NOT RUN — Lean 4 toolchain absent.** Probe is written and its NOT-RUN path was
executed. No result is claimed.

| Field | Value |
|---|---|
| Question | Can Lean 4 certify that a task intent and its falsification test cannot both be satisfied, before implementation begins? |
| Verdict | **NOT RUN** |
| Missing dependency | `lean`, `lake`, `elan` — all absent (`command -v lake` → nothing). `elan.lean-lang.org` is outside the sandbox's allowed hosts, so Lean cannot be installed here. |
| Probe | `PROBE.sh` (self-contained; writes its own `lakefile.lean` + sources, builds, audits `sorry`) |
| Check command | `lake --version && lean --version` |

## What was verified here [VERIFIED]

The probe was executed in this sandbox to confirm its failure path is honest rather than a
silent success:

```
$ ./PROBE.sh
NOT RUN — lake not found. Install Lean 4 (elan) first.
EXIT=3
```

`bash -n PROBE.sh` → syntax OK. The script exits **3** (not 0) when the toolchain is missing,
so a CI job that treats exit 0 as PASS cannot mistake NOT RUN for a pass.

## Design of the probe (what it will do on a host with Lean)

Three pieces, and the third is the one that matters for credibility:

1. **`SpecGuard/Basic.lean`** — the model: `Impl := Nat → Bool`, `conflicting` (no impl
   satisfies both), `jointlySatisfiable`, plus the bridge theorem
   `conflict_excludes_joint : conflicting i t → ¬ jointlySatisfiable i t`. Without that bridge
   a "conflict proof" would be a proof about a definition nobody uses.
2. **`SpecGuard/Pair1.lean`** — a pair that is *provably* conflicting
   (`impl 0 = true` vs `impl 0 = false`), closed with `Bool.noConfusion`. This is the
   harness-can-certify-anything control: if Pair 1 fails to build, the probe is broken, not
   the idea.
3. **`SpecGuard/Pair2.lean`** — the honest case: intent "Augment is monotone" vs test "a
   SUPPORTS edge lowers confidence". It models one Augment step
   (`c ↦ c + 0.25*(1-c)`) and leaves `no_strict_decrease` with a **deliberate `sorry`**, so
   the script reports INCONCLUSIVE rather than inventing a PASS.

The script prints a `sorry` count per file and states the rule: *certified = builds AND
contains no `sorry`*. An INCONCLUSIVE pair may never be promoted to certified by deleting the
audit.

## The finding that matters even though P2 did not run [INFERRED]

Gate 0's value is bounded by whether the intent can be *modelled*, not by whether Lean can
prove things. Pair 2 demonstrates the shape of the problem: "SUPPORTS is monotone in
confidence" is expressible; "the orchestrator reads stdin within 50 ms" (§5.1 gate 1) is not,
without a model of the process, the ring and the clock. A Gate 0 that certifies only the
easy half would give a false sense of coverage — the exact vacuity failure that Gate 1b
(§5.5) exists to prevent on the policy side.

So the proposal for v2.0 is narrower than "adopt SpecGuard":

* Gate 0 is a **pre-execution check on the intent/test pair**, placed between "task accepted"
  and "first line of code", producing one of three outcomes: `CERTIFIED_CONFLICT` (stop),
  `CERTIFIED_COMPATIBLE` (proceed), `INCONCLUSIVE` (proceed, but the pair is tagged so that a
  later failing gate can be traced to an unformalised intent).
* Only algebraic/structural intents are eligible: the §2.6 operators, the §2.4 schema
  constraints, the §4.1 canonical-serialisation properties. Timing, syscall and sandbox
  behaviour are explicitly out of scope for Gate 0.

## To run it

```
cd docs/prototypes/P2_specguard && ./PROBE.sh        # needs lake; 30 min cap in the caller
```

On success the output to record is: does `SpecGuard/Pair1.lean` build (harness works), and
does `Pair2` close without `sorry` (and if it closes, *read the proof* before believing it —
`nlinarith` on `Float` is not the same as on `ℝ`; a faithful model should use `NNReal` or
`ℚ`, and that change is expected once the probe runs).

## Non-findings

No claim is made about Lean's speed, about whether 1 of 3 pairs certifies within 30 minutes,
or about whether the real §2.6 operators are formalisable at all. Those are exactly the
questions the probe exists to answer, and they are unanswered.

## Correction to the brief's own pass criterion

The brief reads: "PASS: at least 1 of 3 conflict-pairs gets a machine-checked proof." Pair 1
is a *constructed* trivial contradiction. If it were the pair that certified, the criterion
would be satisfied by a harness self-test rather than by a finding about ULTRON's acceptance
criteria. When this runs, report the two counts separately: **harness-control certified** (does
the machinery work) and **real-pair certified** (does ULTRON benefit). Only the second is
evidence for adopting Gate 0.
