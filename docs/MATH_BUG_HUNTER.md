# Math bug hunter — bugs by maths, not by guessing

## TL;DR

- `tools/math_bug_hunter.py` finds bugs with **machine-generated cases and
  measured coverage**, not hand-picked examples. The only human input left is
  stating each contract (the oracle); everything else is computed.
- Full run (2026-12-26): **94,696 cases, 0 violations, ~8 s**, exit-code CI-safe.
- **Self-test proof:** 6 planted mutants (off-by-ones, swapped ladder,
  flipped parser verdict…) — hunts **kill 6/6** without any hand-written case for them.
- **Mutation score:** 32 AST mutants (comparison flips in `evaluate`/`decide`,
  bound-constant ±1 in `parse_action`) generated from the source itself —
  **32/32 killed**.
- **Hybrid engine:** pure combinatorics (boundary neighbours, t-way covering
  arrays) runs in an optional std-only Rust core (`crates/math-hunter`,
  built + parity-tested in CI); everything subject-coupled stays in Python.
  Absent binary ⇒ exact pure-Python fallback. Coverage is **always recounted
  in Python from returned rows** — the engine is never trusted.
- It found bug #9 below (raising approver crashing sessions) and pins #10.
- Run: `python tools/math_bug_hunter.py --scale full` (add `--json report.json`).

## How maths replaces guessing

| Technique | What it does | Why guessing loses |
|---|---|---|
| **AST constant mining** | Extracts all 74 numeric literals from the 4 modules; domains are built as `c−1, c, c+1` (or `nextafter` for floats) around each | Boundaries come from the code, incl. ones nobody remembers (2.2 GB tier steps, 240-char caps, 0.8 ratios) |
| **Covering arrays** | Greedy t-way covering arrays (t=2 default, `--t-way 3|4` with the Rust core): the ledger reports tuples covered / tuples possible, **recounted from the returned rows every run** | Hand tests sample pairs accidentally; this proves none are missed — and a lying ledger is impossible (see self-audit) |
| **Exhaustive domains** | Full boolean space × boundary numerics (emergency ladder), full gate truth table, every x∈[0,1000] for pixels, **every truncation offset** of generated GGUF blobs | Removes whole bug classes (threshold flips, prefix crashes) by enumeration |
| **State-graph exploration** | BFS computes the reachable transition graph of CircuitBreaker / ModelSwitcher from a reference model; every transition is replayed on the real object (64/64 switcher transitions, both breaker limits) | Sequence guessing can't prove state coverage; BFS can |
| **Grammar oracle fuzz** | GGUF blobs generated from the format grammar, so the expected parse is known **by construction**; thousands of garbage inputs must never crash | Oracle-free and crash-free over inputs nobody designed |
| **Generic shrinking** | Any counterexample is delta-minimised automatically (ints→0, lists→sublists, strings→prefixes) before reporting | Minimal repros, no manual reduction |
| **Mutant self-test** | Six planted faults must be detected by the hunts (`--self-test`) | Proves the machinery works — trust is measured, not asserted |
| **AST mutation scoring** | Operator flips + bound ±1 mutants generated from `evaluate`/`decide`/`parse_action` source, killed differentially against the originals on generated inputs | Measures hunt strength against faults nobody planted by hand; survivors expose masked branches and input-grid gaps |
| **Line coverage** | `sys.settrace` measurement of subject lines executed during hunts (reported, not gated) | Shows which code the maths actually reaches (quick run: context_manager 65%, model_discovery 57%, computer_use 53%, emergencies 23% — the last is mostly catalogue data + uncalled helpers) |

## Hunts (full-scale ledger, 2026-12-26)

estimate 310 · extractive 201 (357/357 pairs) · context 4,031 (1,166/1,166
pairs + ctx-ladder monotonicity) · carryover 947 (758/758) · handoff 46
(102/102) · emergencies 54,528 (256/256 booleans × 745/745 numeric pairs) ·
breaker 6,578 (graph + exhaustive sequences ≤7) · switcher 66 (64/64
transitions) · gate 1,940 · parse 988 · pixels 14,031 · sessions 672
combinatorial · gguf 4,129 · classify 445 (539/539) · selection 432
(412/412) · merge-verify 540 · scan 160 · parsers 4,652 (3,000 garbage +
297/297 loopback pairs). **Total 94,696 cases, 0 violations, 6/6 planted
mutants killed, AST mutation score 32/32.**

`--scale quick` runs the same hunts reduced (~43k cases) plus self-test,
mutation scoring and coverage measurement — CI uses it.

## Bugs found by systematic domains (beyond the original 8)

| # | Bug | Caught by |
|---|---|---|
| 9 | Raising approver crashed `ComputerUseSession.run()` (every other provider fault ends the session cleanly) | sessions hunt: approver class `raising` × modes × scripts cartesian |
| 10 | `PolicyGate.decide` raised `TypeError` on unhashable category (list/dict) via direct `Action` construction | gate hunt: type-jungle category values `[]`, `{}` |

Both fixed fail-closed (`approval_failed` → blocked; non-string category →
sensitive → review/block) and pinned in the suites.

## Hybrid engine: Rust core + Python shell

The split follows the work, not fashion: boundary-neighbour generation and
t-way covering arrays are pure integer combinatorics (the hot loops), while
AST mining, in-process execution and monkeypatch mutants are welded to
Python. So:

- `crates/math-hunter` (std-only, no dependencies — same pattern as
  `crates/odp-scanner`) speaks a tiny index-only protocol:
  `BOUNDARIES` (c−1/c/c+1, IEEE nextafter by bit-stepping) and `COVER`
  (greedy t-way, seeded; `TOOLARGE` past caps). No subject values cross.
- Python **recounts** coverage from returned rows and validates boundary
  output bit-for-bit in parity tests (`tests/test_rust_math_hunter.py`,
  run in CI against the built binary). A buggy engine can slow the hunter
  down, never silently weaken it: failures disable the engine for the rest
  of the run and the exact pure-Python path takes over (t>2 degrades
  honestly to t=2, visible in the ledger's `t=` field).
- CI builds the crate (`cargo test` + release build in the `rust-scanner`
  job); the `validate-hub` job deliberately runs the hunter **without** a
  binary so the fallback path is proven every run.

## Bugs found in the hunter itself (v1 self-audit)

The user asked for bugs in the script itself; the audit found real ones,
all fixed and regression-pinned in `test_math_bug_hunter.py`:

| Defect | Effect | Fix |
|---|---|---|
| Ledger printed `total/total (100%)` from the generator's own claim, never recounting rows | Quick-mode emergencies claimed 745/745 while its 48 sliced rows covered ~80%; worse, see next row | Coverage always recounted in Python from rows actually used (`cover()` returns recount; quick slice recounts too) |
| `pairwise()` removal used `==` on values while keys were repr-keyed | `1 == True == 1.0` conflation silently dropped genuinely uncovered pairs — full emergencies really covered 625/745, context 160 rows instead of 451, **while claiming 100%** | Repr-exact removal + gain counting; regression test with `[1, True, 1.0, 2]` domain |
| `--hunts selftest --no-self-test` ran 0 cases and exited 0 PASS | Vacuous success — the worst CI outcome | Zero-work runs FAIL (rc 1); unknown hunt filter is rc 2; `selftest` token no longer selects all hunts |
| `_LineTracer` called `Path.resolve()` on every trace event | 48 s hunts | Filename-resolution cache (13× faster); `sys.settrace` global hook only on `call` events |
| 5 AST mutants initially survived mutation scoring | Looked like equivalent mutants | All were harness input gaps (masked 0.8 branch, untested disk=1.0/RAM=0.5/scroll ±1001 boundaries) — grids extended, now 32/32 |

The recount machinery is what caught the first two: once the ledger stopped
trusting the generator, the generator's own defect became visible. That is
the hunter's philosophy applied to itself.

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
- Line coverage is measured over all executable lines including the
  import-time module body, so percentages understate function-level
  coverage; treat it as guidance for future hunts, not a gate.
- Without the Rust binary the Python fallback covers t=2 only; `--t-way 3|4`
  then degrades to t=2 (honestly labelled in every ledger line).
