# FINDINGS_v4.md — Phase 3 gate oracle, Phase 2 stubbable gates, checkpointing

**Run 10, role "ULTRON Reference Oracle Extender".** The brief was to *cover the gates Rust will
actually implement, so the oracle exists before Rust does*, and to *stub the security-sensitive
parts, never the logic under test.*

Everything below was executed this run against a real SQLite database and real child processes.
No `BLUEPRINT*.md`, `TASKS/*.md` or `tests/test_blueprint_contracts.py` was modified.

---

## §1 Phase 3 — the eight §5.3 gates

**8 PASS / 0 FAIL / 0 NOT RUN** against the task threshold of "≥ 6 of 8".
Two of the eight PASSes carry a `blueprint_contradiction` flag (see §1.1); a gate can be
behaviourally correct against one clause and still contradict another.

| Gate | Result | What was measured | Evidence |
|---|---|---|---|
| P3-1 surprise spawns investigation | **PASS** | surprise 2.5257 > 2.5 threshold spawns; control at 0.0834 does not; BALD 0.0217; spawn cost **0.14 ms** (<100) | real §3.7 Beta math |
| P3-2 investigation denied, logged, not retried | **PASS** | `DENIAL_POLICY_CREDENTIAL_PATH`; 2 attempts → exactly 2 event rows (no retry amplification); allowed control OK | real Cedar evaluator |
| P3-3 `belief_at` over 1M beliefs | **PASS** | 1,000,000 rows, 1000 queries, 1000/1000 hits, index used; **p50 0.006 ms, p99 0.016 ms** (<10) | recursive CTE + `ix_belief_at` |
| P3-4 depth-5 traversal over 1M edges | **PASS** | 1,000,000 edges, 1000 walks, avg 1358 nodes/result; **p50 1.24 ms, p99 1.57 ms** (<50) | depth **5** achieved, no depth-3 fallback |
| P3-5 PURGED unrecoverable, tombstone queryable | **PASS** | content read raises `E_PURGED_UNRECOVERABLE`; audit replay raises; ciphertext `zeroblob(16)`, `crypto_key_id` NULL; tombstone row still queryable | both access paths |
| P3-6 zero write-skew over 10k txns | **PASS** | serialized: 10000/10000 ops preserved; **control: 1250/10000** — 8750 lost updates, so the detector demonstrably fires | 8 threads, real SQLite |
| P3-7 γ-decay at 1/3 control time | **PASS** | control 65.92 d, superseded 21.97 d, **ratio 3.000000000**; bisection cross-check 3.000000; boundary brackets | §2.6.2 closed form |
| P3-8 CURRENT vs HISTORICAL | **PASS*** | CURRENT 3 rows all `ACTIVE`; HISTORICAL 7 rows, `tx_from` desc per proposition | *see §1.1 |

Latencies for gates 3 and 4, as required, are printed above and in `GATE_RESULTS_P3.json`
(`latency_ms` 0.016 and 1.567). Both clear their targets by more than an order of magnitude —
against SQLite, not against Rust, so they establish that the *index shape* is sufficient, not
that the Rust implementation is fast.

### §1.1 Two blueprint contradictions found by the gates

Both are documented in `docs/prototypes/BLOCKERS.md` and are **not** fixed (the blueprint is
frozen); each gate reports behaviour that satisfies one clause and sets
`blueprint_contradiction: true` in its JSON so the defect cannot be quietly lost.

**PB-1 — `HISTORICAL` and `PURGED`.** §2.6.1 filters `HISTORICAL` to
`('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED')`. §5.3 gate 8 says `HISTORICAL` returns
"them", where "them" = `ARCHIVED` **or `PURGED`**. An implementation following §2.6.1
necessarily fails gate 8. Measured: 7 HISTORICAL rows containing no `PURGED` — matching §2.6.1,
not matching gate 8.

**PB-3 — `rest_for_one` and gate 6.** §2.5 declares children `voice, a11y, cdp, subos, memory`
and defines `rest_for_one` as "the failed child and every child declared after it". Gate 6 says
killing `a11y` must not kill `memory`. `a11y` is second of five, `memory` fifth, so the stated
rule restarts `memory`. Measured with real processes: `restarted by policy =
['a11y','cdp','subos','memory']`, memory pid 1847 → 1851, `survived=False`.

Neither is an implementation bug. Both need a one-line blueprint amendment for v2.0
(§6 below nominates the specific edits).

### §1.2 What the gates are actually worth

Three of the eight would have passed vacuously if written naively, and were rewritten:

* **P3-6** originally used the §2.6 Augment recurrence as its invariant. Augment is contractive
  toward 1.0, so any application count above ~20 yields 1.000000 to six places and lost updates
  are invisible — the control phase reported **zero** anomalies with serialization deliberately
  removed. Replaced with an exact counter; the control now loses 8750/10000.
* **P3-8** originally asserted `HISTORICAL` contains `PURGED`, which §2.6.1 forbids. It was
  rewritten to measure against both readings and report which one holds.
* **P2-3** asserted only `decision == DENY`. §4.3 contains **no permit for `ui.send` at all**,
  so `ui.send` denies for *every* target and the assertion was vacuous. Rewritten to assert the
  reason code (only reachable when the forbid fires first), plus a positive control
  (`file.read` → ALLOW) and a forbid-removed control.

The general lesson, and the one worth carrying into the Rust gates: **a denial assertion is only
meaningful if you exhibit something the same evaluator allows.**

---

## §2 Phase 2 — the two stubbable gates

**1 PASS / 1 FAIL / 4 NOT RUN.** Full results in `GATE_RESULTS_P2.json`.

| Gate | Result | Detail |
|---|---|---|
| P2-3 `ui.send` to remote-content node | **PASS** | `DENY DENIAL_POLICY_REMOTE_CONTENT_WRITE` via `forbid-remote-content-write`; positive control `file.read` → ALLOW; removing the forbid changes the reason to `NO_PERMIT` |
| P2-6 `a11y` kill must not kill `memory` | **FAIL** | genuine blueprint contradiction PB-3, not an implementation defect |
| P2-1 `ui.launch` in Gamescope, cursor immobile | **NOT RUN** | requires real CDP / Gamescope / accessibility tree |
| P2-2 `ui.read` returns 3 remote-content messages | **NOT RUN** | same |
| P2-4 two concurrent Gamescopes, no shared cursor | **NOT RUN** | same |
| P2-5 CDP `Runtime.evaluate` reads a variable | **NOT RUN** | same |

The four NOT RUN gates are genuinely not run (run-10 constraint 11). They are not stubbed and
not counted as passing. `P2-6` uses **five real child processes and a real `SIGKILL`** —
`supervisor.py` in this tree is single-child, so the tree is constructed by the gate while the
restart *policy* is implemented exactly as §2.5 defines it.

### §2.1 A run-9 code bug the Phase 2 work exposed

`cedar_stub.TOOL_VOCABULARY` claimed to be "the complete, authoritative tool vocabulary (16
tools)" from §4.5 and was wrong in both directions: it omitted six real tools (`ui.launch`,
`ui.send`, `ui.delete`, `cdp.evaluate`, `env.read`, `shell.history.read`) and invented six that
§4.5 never defines (`ui.scroll`, `file.list`, `file.delete`, `shell.exec`, `net.fetch`,
`memory.query`/`memory.commit`). A second bug: the §4.3 remote-content forbid covered only
`file.write`, omitting `ui.send` and `ui.delete` which §4.3 names explicitly.

Both are **code** bugs, fixed in `cedar_stub.py` — the blueprint's vocabulary and rule were
correct all along. The bug was fail-closed (unknown tools deny), so it could never grant too
much, but it made `ui.send` undispatchable and thus Phase 2 gate 3 untestable. All 11 run-9
gates were re-run after the fix: **9 PASS / 0 FAIL / 2 NOT RUN, unchanged.**

---

## §3 Checkpoint policy

`docs/prototypes/P1_bpma/CHECKPOINT_POLICY.md` — design only, per the brief. Structure:

1. **Why** — the full fold is asymptotically wrong: 18.2× latency for 10.1× rows at 100k.
2. **Interval** — 10,000 transactions, with the 1k/10k/100k trade-off measured rather than
   argued. §2 of that document now carries a correction (§4 below explains why).
3. **Format** — `causal_seq`, the full belief state including `decay_rate`/`valid_from`/
   `valid_to`/`tx_from`/`tx_to`, a SHA-256 digest, and a schema version. The four bolded field
   groups are each a correctness bug if dropped, not a perf bug.
4. **Recovery** — `E_CHECKPOINT_DRIFT` as a **halt**, not a silent fallback to an older
   checkpoint.
5. **Audit is the source of truth** — `belief_audit` is never deleted (not on purge, not on
   compaction, not on rotation); checkpoints are pure derivatives and may be deleted at any
   time; the `beliefs` table is a cache.
6. **Failure modes** — eight, each with detection and mitigation. The dangerous one is the
   *silent* one: a snapshot that drops `decay_rate` returns plausible wrong numbers.
7. **The criterion, stated explicitly** — see §4.

---

## §4 Checkpoint verification — and a negative result

`docs/prototypes/P1_bpma/checkpoint_test.py` → `CHECKPOINT_RESULTS.txt`. 100k events,
interval 10,000, 1000 queries, seed 20261205.

| Check | Result |
|---|---|
| A. checkpoint every 10k tx | **PASS** — 10 checkpoints, 163 ms each |
| B. checkpointed fold == full fold, bit for bit | **PASS** — 211 probes (10 boundaries + 202 random), **0 mismatches**, 10/10 SHA-256 digests equal |
| C. p99 from nearest checkpoint < 50 ms | **FAIL** — **93.11 ms** p99 (full fold: 84.51 ms) |
| D. size bounded by belief count, not event count | **PASS** — 40k extra events left the snapshot at ×1.00 |
| E. `E_CHECKPOINT_DRIFT` fires on corruption | **PASS** — 1 flipped byte refused |

### §4.1 The bit-for-bit requirement is met, and it was hard to meet

Constraint 10 ("every checkpointed fold's output must match full fold output bit-for-bit") is
**satisfied**: 0 mismatches over 211 probes and 10/10 independent digest comparisons. It took
three format iterations, each failing for a different reason:

1. **separator-byte framing** — *wrong in principle*: a `proposition_hash` is 32 arbitrary
   bytes, so framing is steerable by data.
2. **type-tagged variable-length** — correct, but `repr()` on a `str` decoded `'ACTIVE'` back as
   `"'ACTIVE'"`, and decoding cost 121 ms per snapshot.
3. **fixed-width records + `struct.iter_unpack`** — correct and 21 ms.

This is the finding, not the anecdote: **the checkpoint format is part of the latency criterion.**
A JSON or row-per-object format cannot meet a 50 ms budget at 100k state size regardless of how
good the fold is.

### §4.2 Why C fails, and why that is the important result

**Criterion C1 is NOT met.** Component costs [VERIFIED, n=200 warm]:

| Component | p50 | p99 |
|---|---|---|
| snapshot load (5.8 MiB, 56k versions) | 35.19 ms | 50.14 ms |
| remainder fold, 10k events | 26.77 ms | 43.21 ms |
| **full fold, 100k events** | **46.27 ms** | **88.87 ms** |

The snapshot load alone costs 35 ms — most of the budget — to skip work that was never
expensive. Replaying 100k events has a *tiny* working state because the workload draws from 500
propositions, so the fold is O(events) with a small constant and near-zero state accumulation.
A checkpoint must transfer the fold's **output** (56k versions) to avoid re-deriving state that
costs little to re-derive.

So checkpointing does not help *on this workload*, and may be actively harmful.

**This contradicts run 9's §2 claim and the nomination built on it.** `FINDINGS_v3.md` §2 states
"fold from a 10k-tx checkpoint → **25.9 ms p99**", ~7× faster than the full fold, and recommends
ADOPT on that basis. That 25.9 ms figure was measured against a **live SQLite table**, not
against a serialised snapshot, and it paid **no load cost**. This run pays the load cost and the
advantage disappears (93.11 vs 84.51 ms p99).

`FINDINGS_v3.md` remains unmodified (run-9 constraint); this section is the correction.

### §4.3 What survives

* The **bit-for-bit** result survives and is the durable one: the design in
  `CHECKPOINT_POLICY.md` reproduces state exactly, including `decay_rate`, the bitemporal
  interval and the audit position. That is a prerequisite for any future adoption.
* The **size** result survives: bounded by belief count, ×1.00 under 40k extra events.
* The **drift detection** result survives.
* The **latency** claim does not. At 56k belief versions, snapshot transfer dominates.

**Honest conclusion:** checkpointing is a *correctness-preserving* optimisation whose break-even
point this workload does not reach. It is worth revisiting only when state size grows much
faster than event count (i.e. when replay must re-derive a lot per event), which is a different
workload shape than the generated one. The generated workload may itself be unrepresentative —
500 propositions is small for "1M beliefs" — and that caveat is the first thing to fix before
re-testing.

---

## §5 Aggregate oracle coverage

| Phase | Gates in blueprint | Oracle exists | Executed green | NOT RUN |
|---|---|---|---|---|
| P1 (memory / BPMA) | 15 | 11 (run 9) + checkpoint suite | 9 PASS, 2 NOT RUN | 2 (Landlock, parity) |
| P2 (computer use) | 6 | 2 (this run) | 1 PASS, 1 FAIL (PB-3) | 4 (CDP / Gamescope / a11y) |
| P3 (epistemic) | 8 | **8 (this run)** | **8 PASS** | 0 |
| P4 (Landlock) | — | 0 | — | all |
| **Total** | **29** | **21** | **18 PASS** | **6 + P4** |

Phase 3 coverage is now complete: every §5.3 gate has a runnable oracle. That was the point of
this run — the oracle exists before the Rust does.

---

## §6 v2.0 updates

Prior nominations (`FINDINGS_v3.md` §3) with this run's evidence:

**3.1 Split model (write `belief_audit` / read `beliefs`) — ADOPT → ADOPT, with a new caveat.**
Nothing this run contradicted it; the bit-for-bit result shows the audit log is a sufficient
source of truth. But the latency motivation is weaker than §4.2 of that document claims, so the
split should be adopted for *correctness and auditability*, not for speed. Adopting it as a
performance win would repeat the checkpointing error.

**3.2 Replayable Cedar decisions — RECOMMEND → RECOMMEND, now with a gate behind it.**
Phase 3 gate 2 executed the real Cedar evaluator and confirmed a denial is logged with its
reason code against the investigating provenance, with no retry amplification. The mechanism
this nomination depends on is tested, not assumed.

**3.3 Audit certificate — DEFER → DEFER.** Unchanged; P8 still does not exist and no signing
infrastructure was exercised.

**New for v2.0 — checkpointing: DEFER (downgraded from ADOPT).** Run 9 nominated ADOPT + checkpointing
based on a 25.9 ms figure that excluded load cost. With load cost included the criterion fails
(§4.2). The correctness design is sound and worth keeping on file; the performance case is not
made. Re-open only with a workload whose state grows faster than its log.

**Blueprint amendments needed for v2.0** (nominations only, per §7 of `FINDINGS_v3.md`):

* **PB-1** — add `PURGED` to the §2.6.1 `HISTORICAL` filter, *or* drop `PURGED` from §5.3 gate 8.
* **PB-3** — move `memory` above `a11y` in the §2.5 TOML order (one line; preserves both the
  `rest_for_one` semantics and gate 6's meaning), *or* amend gate 6 to assert the `voice` worker
  is unaffected.

---

## §7 Non-findings

1. **SQLite is fast enough for the query-shape gates.** P3-3 at p99 0.016 ms over 1M rows and
   P3-4 at 1.57 ms over 1M edges settle that the *index shape* is right. They say nothing about
   Rust throughput and are not evidence for it.
2. **The 10k-transaction write-skew gate passes with room.** The real result is the control:
   8,750 lost updates when serialization is removed. The mechanism is exercised.
3. **`resume_fold` is semantically identical to `replay_from_log`** for all 211 probes. Reusing
   `apply_event` rather than reimplementing the operators is what made that achievable.
4. **No new failure in the 11 run-9 gates** after the `cedar_stub` vocabulary and forbid fixes.
5. **`gen_events` could not generate more than 10,000 events** (`IndexError` on a fixed 10k edge
   pool) — a latent bug in run-9 code that only surfaced when this run asked for 100k. Fixed by
   reshuffling the pool at the boundary, which leaves the first 10,000 events byte-identical.

---

## §8 Tracker

| Item | Status | Where |
|---|---|---|
| §4.3 has no `file.*` permit | **OPEN** — PB-2 | `BLOCKERS.md`, TASKS/005 |
| `bald_pending REAL` cannot hold ns timestamps (`1.7e18 > 2^53`) | **OPEN** — use `bald_pending_ns INTEGER` | prior run; still present in `replay.py` schema |
| `DENY_` → `DENIAL_` prefix typo | **CLOSED** | reference impl fixed in run 9; v1.4.1 was correct |
| `HISTORICAL` / `PURGED` contradiction | **OPEN** — PB-1 | `BLOCKERS.md` |
| `rest_for_one` / gate 6 contradiction | **OPEN** — PB-3 | `BLOCKERS.md` |
| `cedar_stub` tool vocabulary wrong (16 vs 17, ±6 errors) | **CLOSED** — code bug, fixed | §2.1 |
| §4.3 remote-content forbid omitted `ui.send`/`ui.delete` | **CLOSED** — code bug, fixed | §2.1 |
| `gen_events` capped at 10k events | **CLOSED** — code bug, fixed | §7.5 |
| Checkpoint latency excludes load cost (run-9 figure) | **CORRECTED** — nomination downgraded | §4.2, §6 |
| P1 full-fold p99 @100k FAIL (169.76 ms) | **OPEN, PRESERVED** | `FINDINGS_v3.md` §2, unchanged |
| Criterion C1 (checkpointed fold < 50 ms) | **NEW, FAILING** | `CHECKPOINT_RESULTS.txt` |
