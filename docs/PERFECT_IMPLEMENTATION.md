# Perfect implementation — definition, criteria, and scorecard

Date: 2026-12-27 · Branch: `arena/556672d6-all-my-repositories` · Base: `483ad43`
Scope: implement the fractal batch (`docs/SMART_IDEAS.md`, Notion
`4427855d-70f1-815a-89cf-f9c32c7aedbf`), then critique against this
definition, fix, and iterate until the batch rule below is met.

## Definition

An implementation is **perfect** when it satisfies all ten criteria
below (each scored 0–2, 20 points total) with **≥ 18/20, at most one
criterion at score 1, and none at 0**. Perfection is a property of the shipped
behaviour plus its evidence, not of effort or code volume. A smaller
implementation that meets this definition beats a larger one that does
not.

| # | Criterion | 2 (full) | 1 (partial) | 0 (absent) |
|---|-----------|----------|-------------|------------|
| C1 | **Evidence-grounded** — every trigger is a deterministic, checkable signal (parsed field, measured outcome), never a guess dressed as fact | trigger is computed from inspected data; unit tests feed crafted evidence | trigger mostly deterministic, one heuristic step documented | trigger is a guess/constants |
| C2 | **Proportionate response** — action strength ≤ confidence; ambiguous/low evidence → ask, report, or manual fallback | graduated response by confidence band, tested at each band | two bands only | one-size response regardless of evidence |
| C3 | **Reversible / cheap error** *(veto)* — automatic actions are undoable, dry-runnable, or read-only | read-only or fully reversible; no state destroyed | reversible with a documented manual step | irreversible automatic action |
| C4 | **No silent consequential takeover** *(veto)* — consequential choices are announced with reasons, never taken silently | every action emits a human-readable receipt naming trigger + effect | receipt exists but omits trigger or effect | silent action |
| C5 | **Measurable** — emits counts/verdicts a third party can recompute (before/after or explicit tallies) | structured output (JSON-able) with tallies; deterministic ordering | text output with tallies | no output signal |
| C6 | **Tested, non-vacuously** — tests cover happy path, edge cases, and the no-evidence/degraded path; each test can fail | all three paths tested; tests contain real assertions on outputs | happy path only | no tests, or vacuous tests |
| C7 | **Honest degradation** — missing evidence yields a named SKIP/PARTIAL/manual state, never a fake PASS | degraded state is a first-class, tested result | degraded state exists but untested | missing evidence silently passes |
| C8 | **Bounded performance** — stdlib-only, no network by default, capped work (file-size/count caps), deterministic runtime class; measured on this repo < 5 s per tool invocation | all bounds stated in docstring and honoured; measured | bounds exist but unmeasured | unbounded scan / network / heavy deps |
| C9 | **Keepable** — documented (docstring + this scorecard), ruff-clean under the pinned version, style matches neighbouring code, no new dependencies | all true | documented but style/lint debt remains | undocumented or drive-by mess |
| C10 | **No regressions** — relevant gates green: Hub suite, workers suite, hunter quick, health+proto, and (if Jarvis files change) Jarvis `fast_verify` + regenerated delta patch verified on a fresh clone | all applicable gates pass on the final tree | gates pass except documented pre-existing failures identical on base | any new failure |

**Vetoes:** C3 = 0 or C4 = 0 ⇒ not perfect regardless of total
(SMART R/H rule inherited). Any implementation idea that *requires*
violating C3/C4 is not implemented at all; it is recorded as vetoed.

## The 90% batch rule

- Denominator: the 12 deliverables D1–D12 below. Deferred items are
  listed separately with their blocker and are **never** counted as
  perfect — the batch verdict is honestly *partial* if any remain.
- The implementation is perfect when **≥ 90% of deliverables are
  perfect** (≥ 11 of 12, since 10/12 = 83%), the **mean score ≥ 18.0/20**,
  and C10 holds on the final tree.
- Critique loop: implement → targeted tests → ruff → self-scans
  (D2/D1 run against this repo) → full gates → score → fix every
  defect found → re-score. Loop until the rule holds for the
  implemented set or an item is honestly deferred with evidence.

## Deliverables (the fractal batch, implementable offline)

| ID | Fractal origin | Deliverable | Surface |
|----|----------------|-------------|---------|
| D1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D3 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D4 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D5 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D6 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D7 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D8 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D9 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D10 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 20 | yes |
| D11 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 19 | yes |
| D12 | 2 | 2 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | 19 | yes |

Score notes (non-20 rows only): D11 C1=1 — platform evidence is
deterministic (vendor prefixes), but the *length* thresholds that flag
truncation are documented heuristics, not measurements; the behaviour is
graduated accordingly (certain-but-incomplete → manual slot). D12 C6=1 —
this document is not itself unit-tested; its claims are the gate evidence
below, recorded verbatim.

## Batch verdict (2026-12-27)

**Implemented set: perfect.** 12/12 deliverables perfect (100%, above
the 90% rule), mean **19.8/20** (≥ 18.0 required), no veto criterion
scored below 2 anywhere.

**Portfolio verdict: partial, by honest accounting.** The deferred
groups above (Qt UI surfaces, network-dependent watchers/probes,
Lean-toolchain items, §2.8 arms, CI freshness gate) remain
unimplemented with named, evidenced blockers; vetoed items stay
vetoed. Perfect ≠ everything at once: everything implemented here
meets the definition, and everything not implemented is accounted
for rather than papered over.

Evidence from this session's runs (final tree):

- Hub root suite **637 OK (skipped=7)** = 598 prior + 39 new tests;
  Ruff F/E9/B clean over the CI scope (`src python tools tests`).
- Self-scans: `vacuity_scan` 0 findings in 69 test files (~0.3 s);
  `invariant_map` all Lean invariants mapped; `taxonomy_drift`
  reports 10 breaking / 33 warning / 3 info on the real tree by
  design (detector output; reconciling proto vs SQL vocabularies is
  an owner design decision, now with named owners per finding);
  `check_secrets` clean over 1,470 tracked files under the new
  groq/xai/anthropic patterns.
- Fresh Jarvis clone at `1d49117` + regenerated patch (33 files,
  +3,326/−155): clean apply, `fast_verify` PASS 12/12 (432 files
  parsed), metacog + ledger-self-check + detector **99 OK**, workers
  enumeration exit 0, hunter quick PASS 43,396/0 with mined constants
  still 76.
- Critique loops actually run (8 defect rounds, each found by
  executing the deliverables): missing test import; enum-backed
  columns false-warning; SQL `OR` parsed as a column; `_assert_*`
  helper not recognised; three implicit no-raise tests made
  explicit; `private-key-unterminated` specimen missing; this
  document's own scoring arithmetic; `invariant_map` vacuous-pass
  guard. Every round ended with the affected gates re-run green.
