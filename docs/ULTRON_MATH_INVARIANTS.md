# Ultron math invariants — tests that find invisible bugs

## TL;DR

- Example-based tests only catch bugs you already imagined. This suite writes
  each contract as **maths** (bounds, conservation, monotonicity, state
  machines) and checks **every corner** — exhaustive where the domain is
  small, seeded fuzzing where it is not.
- **59 tests, ~2.5 s, stdlib only, deterministic.** Run:
  `PYTHONPATH=python python3 -m unittest discover -s python/ultron_workers/tests -p 'test_math_invariants.py'`
- It found **8 real bugs** the example tests missed (table below); the
  machine-generated hunter (`tools/math_bug_hunter.py`,
  `docs/MATH_BUG_HUNTER.md`) added 2 more. All fixed
  and pinned by regression invariants. The same suite ships inside the
  Ultron-Jarvis integration patch (`registry/patches/`).
- One honest limitation, documented at the bottom (coverage counting).

## The invariants

| IDs | Module | Invariant (plain maths) | How checked |
|---|---|---|---|
| C0 | context | `estimate_tokens(n) = 0 if n=0 else max(1,(n+3)//4)`; error < 1 token | exhaustive n = 0..4999 |
| C0b | context | usable = `int(ctx·(1−reserve))`; invalid budgets rejected | formula grid |
| C1 | context | extractive summary invents nothing: output blocks = a suffix of `(clean[:240])` blocks, in order; complete when cap fits all | 1500 fuzz cases |
| C2 | context | `ok_to_send ⇒ estimated ≤ usable` (budget soundness) | fuzz × ctx ladder |
| C3 | context | conservation: `kept + summarised + dropped = episodic turns`, always | same fuzz |
| C4 | context | protected text present verbatim, in order, in **every** outcome | same fuzz |
| C6 | context | sent form = protected + [≤1 summary] + kept **suffix** | same fuzz |
| C7 | context | kept-verbatim count non-decreasing in ctx; kept is the *longest* fitting suffix (maximality) | same fuzz, 7-value ladder |
| C8 | context | `build_carryover`: length ≤ formula bound; suffix property; monotone for ctx > 0; all ctx ≤ 0 identical | 2000 fuzz × ladder |
| C9 | context | handoff partitions episodic: older-half + recent = all, goal verbatim | 1000 fuzz |
| E1 | emergencies | `evaluate()` = documented precedence ladder, exactly, on the whole signal grid; cited ids ⊆ catalogue | 18,432-case grid + threshold parametrisation |
| E2 | emergencies | interrupt ⇒ SAFE_STOP for all other signals; nominal ⇒ CONTINUE; protected overflow ⇒ SPLIT | 2000 fuzz + corners |
| E3 | emergencies | catalogue ids unique, every field non-empty | direct |
| E4 | emergencies | CircuitBreaker = reference counter machine on **all** event sequences ≤ 8 | exhaustive (×2 limits) |
| U1 | computer-use | gate truth table = reference predicate over kind × category × mode × keys | exhaustive 576 |
| U2 | computer-use | danger monotonicity: sensitive category / delete-key never *loosens* a verdict | exhaustive pairs |
| U4 | computer-use | `parse_action`: raises `ComputerUseError` **or** returns in-spec action — for any input, incl. bools-as-ints and unknown fields | 4000 mutation fuzz + boundary tables |
| U5 | computer-use | `to_pixels`: `0 ≤ px ≤ w−1`, monotone in x, exact endpoints | exhaustive x × 8 widths |
| U6 | computer-use | sessions terminate within fuel; `steps = len(history) = executor calls`; audit steps contiguous; blocked/sensitive never executed without approval | 13 scenarios + 300 random sessions |
| M1 | discovery | GGUF encode→parse differential; KV permutation and trailing garbage change nothing | 600 random files |
| M2 | discovery | **every truncated prefix** parses without raising; `metadata_ok ⇒` fields equal full parse | all prefixes |
| M3 | discovery | deep nesting / garbage / huge counts fail soft, never crash | regression + 8000 fuzz |
| M4 | discovery | size→params monotone; tier boundaries at 3.5/14 B; name beats size; case-invariant | sweeps |
| M5 | discovery | selection hard filters exact: corrupt never selected; size cap on **unrounded** bytes | 800 fuzz |
| M6/M7 | discovery | score monotone in context; unknown < below-min < meets; output sorted; permutation-invariant | ladders + 300 fuzz |
| M8 | discovery | merge: dedup by (provider, name), running wins, first-seen order | 600 fuzz |
| M9 | discovery | corrupt header ⇒ runner never called; runner exceptions are data | table |
| M10 | discovery | ModelSwitcher = reference state machine (defer/apply/emergency rules) | 300 random op sequences |
| M11 | discovery | scan caps honest (`scanned ≤ max_files`, truncated flag), depth, skip-dirs, symlinks, determinism | temp-tree |
| M12 | discovery | server parsers never raise on garbage, ≤256, sane hints (bool/inf/NaN ≠ context); probe touches only allowed loopback URLs | 2000 fuzz + tables |

## Bugs found by the maths (all fixed + pinned)

<!-- #1-#8: invariant suite; #9-#10: math bug hunter (see docs/MATH_BUG_HUNTER.md) -->

| # | Bug | Caught by | Fix |
|---|---|---|---|
| 1 | GGUF parser: `RecursionError` crash on deeply nested arrays (contract: fail-soft) | M3 | depth cap 32 → `metadata_ok=False` (Hub + Jarvis copies) |
| 2 | `prepare()` could return `ok_to_send=True` **over budget** (marker-only summary larger than remaining budget) | C2 fuzz | summary must fit or be dropped-and-counted |
| 3 | Contentless truncation shells (`"[ear…[summary truncated]"`) counted as summarising real turns | C3/C7 trace | truncation retaining <40 chars and <50% is dropped, not counted |
| 4 | Ladder popped **verbatim kept turns** to fit a lossy summary — bigger window represented *less* | C7 trace | kept turns are never sacrificed for a summary |
| 5 | Size-cap filter compared the **rounded** GB display value (1.004 GiB passed a 1.0 cap) | M5 | compare unrounded bytes |
| 6 | Gate **allowed unknown action kinds** (`non_mutating_bogus`) | U1 | unknown kind ⇒ block |
| 7 | `parse_action` raised `TypeError` on unhashable `type`/`category` (list/dict) instead of `ComputerUseError` | U4 fuzz | `isinstance(str)` guards |
| 8 | `_context_hint`: `True` accepted as context 1; `inf` crashed with `OverflowError` | M12 | bool excluded; int conversion guarded (Hub + Jarvis copies) |
| 9 | Raising approver crashed `ComputerUseSession.run()` instead of ending the session blocked | hunter sessions hunt | approver exceptions ⇒ `approval_failed` block |
| 10 | `PolicyGate.decide` raised `TypeError` on unhashable category (`[]`/`{}`) | hunter gate hunt | non-string category ⇒ sensitive (fail-closed) |

## Known limitation (found, classified, not hidden)

`kept + summarised` ("coverage") is **not** monotone in context size, and
cannot be for a greedy-suffix ladder: at a tiny budget everything is
summarised (coverage = all turns); slightly larger, the kept suffix eats the
leftover and the summary is dropped (coverage = kept only). What *is*
guaranteed and pinned: never over budget (C2), nothing unaccounted (C3),
protected always verbatim (C4), and verbatim-kept count monotone (C7).
If full coverage monotonicity is ever required, the ladder must reserve
summary space before filling the suffix — a design change, not a bugfix.

## Scope notes

- Fuzzers are seeded and finite: exhaustive where domains are small
  (C0, E1, E4, U1, U5), sampled densely elsewhere. They find counterexamples;
  they are not proofs over unbounded inputs.
- The token estimator is an estimate: C0 pins its formula and error bound,
  not accuracy against a real tokenizer (that's what the output reserve is for).
- E1's reference ladder is transcribed from `evaluate()`'s docstring — drift
  between documented intent and code is exactly what it catches. Change both
  together.
