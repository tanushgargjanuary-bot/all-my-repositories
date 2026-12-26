# Math bug hunter — bugs by maths, not by guessing

## TL;DR

- `tools/math_bug_hunter.py` finds bugs with **machine-generated cases and
  measured coverage**, not hand-picked examples. The only human input left is
  stating each contract (the oracle); everything else is computed.
- Full run (2026-12-26): **53,378 cases, 0 violations, 1.2 s**, exit-code CI-safe.
- **Self-test proof:** 6 planted mutants (off-by-ones, swapped ladder,
  flipped parser verdict…) — hunts **kill 6/6** without any hand-written case for them.
- It found bug #9 below (raising approver crashing sessions) and pins #10.
- Run: `python tools/math_bug_hunter.py --scale full` (add `--json report.json`).

## How maths replaces guessing

| Technique | What it does | Why guessing loses |
|---|---|---|
| **AST constant mining** | Extracts all 74 numeric literals from the 4 modules; domains are built as `c−1, c, c+1` (or `nextafter` for floats) around each | Boundaries come from the code, incl. ones nobody remembers (2.2 GB tier steps, 240-char caps, 0.8 ratios) |
| **Covering arrays** | Greedy pairwise: every parameter pair is exercised, and the ledger reports pairs covered / pairs possible (100% by construction, verified every run) | Hand tests sample pairs accidentally; this proves none are missed |
| **Exhaustive domains** | Full boolean space × boundary numerics (emergency ladder), full gate truth table, every x∈[0,1000] for pixels, **every truncation offset** of generated GGUF blobs | Removes whole bug classes (threshold flips, prefix crashes) by enumeration |
| **State-graph exploration** | BFS computes the reachable transition graph of CircuitBreaker / ModelSwitcher from a reference model; every transition is replayed on the real object (64/64 switcher transitions, both breaker limits) | Sequence guessing can't prove state coverage; BFS can |
| **Grammar oracle fuzz** | GGUF blobs generated from the format grammar, so the expected parse is known **by construction**; thousands of garbage inputs must never crash | Oracle-free and crash-free over inputs nobody designed |
| **Generic shrinking** | Any counterexample is delta-minimised automatically (ints→0, lists→sublists, strings→prefixes) before reporting | Minimal repros, no manual reduction |
| **Mutant self-test** | Six planted faults must be detected by the hunts (`--self-test`) | Proves the machinery works — trust is measured, not asserted |

## Hunts (full-scale ledger, 2026-12-26)

estimate 310 · extractive 126 (357/357 pairs) · context 3,740 (1,166/1,166
pairs + ctx-ladder monotonicity) · carryover 631 (758/758) · handoff 14
(102/102) · emergencies 14,592 (256/256 booleans × 745/745 numeric pairs) ·
breaker 6,578 (graph + exhaustive sequences ≤7) · switcher 66 (64/64
transitions) · gate 1,940 · parse 621 · pixels 14,031 · sessions 672
combinatorial · gguf 4,129 · classify 297 (539/539) · selection 368
(412/412) · merge-verify 540 · scan 160 · parsers 4,563 (3,000 garbage +
297/297 loopback pairs). **Total 53,378 cases, 0 violations.**

`--scale quick` runs the same hunts reduced (~42k cases, ~1 s) — CI uses it.

## Bugs found by systematic domains (beyond the original 8)

| # | Bug | Caught by |
|---|---|---|
| 9 | Raising approver crashed `ComputerUseSession.run()` (every other provider fault ends the session cleanly) | sessions hunt: approver class `raising` × modes × scripts cartesian |
| 10 | `PolicyGate.decide` raised `TypeError` on unhashable category (list/dict) via direct `Action` construction | gate hunt: type-jungle category values `[]`, `{}` |

Both fixed fail-closed (`approval_failed` → blocked; non-string category →
sensitive → review/block) and pinned in the suites.

## Honest limits

- **Oracles are still human-written contracts** (ladder precedence, gate
  predicate, carryover bound, parse bounds). The hunter proves code ⇔ spec;
  if the spec text and intent diverge, both must change together. This is
  the irreducible minimum — but now it's *only* that.
- Fuzzing is seeded and finite: exhaustive where domains are small, sampled
  (with **measured** pairwise coverage) where large. Not a formal proof over
  unbounded inputs.
- The shrinker is greedy (local minima possible), capped evaluations.
- Performance properties (timing, memory) are out of scope.
