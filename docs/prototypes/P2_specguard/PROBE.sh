#!/usr/bin/env bash
# P2 — SpecGuard Gate 0: can Lean 4 machine-check that a task intent and its
# falsification test cannot both be satisfied?
#
# CHECK COMMAND (run this first, and read the result before anything else):
#     lake --version && lean --version
# If that fails, P2 is NOT RUN. Install Lean 4 via elan:
#     curl https://elan.lean-lang.org/elan-init.sh -sSf | sh
# (elan/lean/lake are absent and unreachable from the authoring sandbox.)
#
# This script is self-contained: it writes every Lean source it needs into a temp
# directory, builds, and reports which pairs got a machine-checked proof.
# A pair with a remaining `sorry` is INCONCLUSIVE — it is never counted as certified.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if ! command -v lake >/dev/null 2>&1; then
    echo "NOT RUN — lake not found. Install Lean 4 (elan) first."
    exit 3
fi
lake --version
lean --version

mkdir -p "$work/SpecGuard"
cd "$work"

cat > lakefile.lean <<'LEAN'
import Lake
open Lake DSL
package specguard
lean_lib SpecGuard where
@[default_target] lean_lib SpecGuard
LEAN

cat > SpecGuard.lean <<'LEAN'
import SpecGuard.Basic
import SpecGuard.Pair1
LEAN

cat > SpecGuard/Basic.lean <<'LEAN'
/- Minimal model. An implementation maps an input id to a Bool observation; a
   "requirement" is a predicate over implementations. -/
def Impl := Nat → Bool

def satisfies (impl : Impl) (req : Impl → Prop) : Prop := req impl

/-- No implementation satisfies both requirements. -/
def conflicting (intent test : Impl → Prop) : Prop :=
  ∀ impl, ¬ (satisfies impl intent ∧ satisfies impl test)

/-- Some implementation satisfies both. -/
def jointlySatisfiable (intent test : Impl → Prop) : Prop :=
  ∃ impl, satisfies impl intent ∧ satisfies impl test

/-- The bridge Gate 0 needs: a conflict proof rules out joint satisfiability. -/
theorem conflict_excludes_joint (intent test : Impl → Prop) :
    conflicting intent test → ¬ jointlySatisfiable intent test := by
  intro hc ⟨impl, hi, ht⟩
  exact hc impl ⟨hi, ht⟩
LEAN

# ---- Pair 1 — CERTIFIABLE.
# Intent: "the orchestrator answers the stdin line" (observation 0 is true).
# Test as mis-specified: "the orchestrator never answers the stdin line"
# (observation 0 is false). These cannot both hold of one implementation.
cat > SpecGuard/Pair1.lean <<'LEAN'
import SpecGuard.Basic
open SpecGuard

def intent_answers_stdin : Impl → Prop := fun impl => impl 0 = true
def test_never_answers  : Impl → Prop := fun impl => impl 0 = false

theorem pair1_conflicting : conflicting intent_answers_stdin test_never_answers := by
  intro impl ⟨h1, h2⟩
  rw [h1] at h2
  exact Bool.noConfusion h2

/-- Sanity: the bridge applies, so a certified conflict really does exclude a
    jointly-satisfying implementation. -/
theorem pair1_gate0 :
    ¬ jointlySatisfiable intent_answers_stdin test_never_answers :=
  conflict_excludes_joint _ _ pair1_conflicting
LEAN

# ---- Pair 2 — the HONEST case.
# Intent: "SUPPORTS is monotone in confidence" (§2.6 Augment).
# Test:    "a SUPPORTS edge lowers confidence".
# These conflict ONLY under a faithful model of the operator. With the toy
# `Impl` above the pair is jointly satisfiable, so the theorem below is FALSE
# and must not be proved — the script reports what Lean says rather than
# pretending. This is the point: Gate 0 only certifies what it can *model*.
cat > SpecGuard/Pair2.lean <<'LEAN'
import SpecGuard.Basic
open SpecGuard

/-- A faithful-enough model of one Augment step: c ↦ c + 0.25*(1-c). -/
def augment (c : Float) : Float := c + 0.25 * (1.0 - c)

/-- Augment is monotone non-decreasing for c in [0,1]. -/
theorem augment_monotone (c : Float) (h0 : 0.0 ≤ c) (h1 : c ≤ 1.0) :
    c ≤ augment c := by
  unfold augment
  nlinarith

/-- The conflicting test would require a strict decrease, which contradicts the
    above. Stated as a target: no c in [0,1] has augment c < c.
    Left as a goal for the target host; `sorry` here is deliberate so the script
    reports INCONCLUSIVE rather than a false PASS. -/
theorem no_strict_decrease (c : Float) (h0 : 0.0 ≤ c) (h1 : c ≤ 1.0) :
    ¬ (augment c < c) := by
  sorry
LEAN

echo "--- building (the caller applies the 30-minute cap) ---"
timeout 1800 lake build 2>&1 | tee build.log
status=$?

echo
echo "--- certification audit ---"
echo "remaining 'sorry' in sources (each one is an INCONCLUSIVE pair, not a PASS):"
grep -c 'sorry' SpecGuard/*.lean || true
echo
echo "certified pairs = theorems that build AND contain no sorry."
echo "P2 exit status: $status (0 = build clean; non-zero = see build.log)"
echo "Copy build.log and the sorry counts into FINDINGS.md. Do not upgrade an"
echo "INCONCLUSIVE pair to certified without removing its sorry."
