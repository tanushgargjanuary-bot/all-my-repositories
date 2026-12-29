# P1@100k — split model at scale, with adversarial sequences

**Result: FAIL.** 1000/1000 reconstructions bit-identical, 5/5 adversarial cases handled,
100/100 crash recoveries — but **replay p99 is 169.76 ms against a 50 ms criterion**. The
criterion was not redefined to make this a pass; see §5 for the measured remedy, which is a
design change for v2.0, not a tweak.

Probe: `split_replay.py` (uses the P10 reference schema, not the bespoke P1 schema).
Raw output: `RESULTS_v2_100k.txt`.

| Criterion | Target | Measured |
|---|---|---|
| reconstructions bit-identical | 1000/1000 | **1000/1000** [VERIFIED] |
| adversarial sequences | all rejected or handled | **5/5** [VERIFIED] |
| crash recovery | 100/100 | **100/100** [VERIFIED] |
| replay p99 @100k | < 50 ms | **169.76 ms** [VERIFIED] — **FAIL** |

---

## 1. Scale

```
events            100000
audit rows        145154          (1.45 audit rows per event)
belief rows        56989          (live projection)
build time          59.7 s        (Python WriteModel, one transaction per mutation)
peak RSS           343 MB
```

The 1.45 ratio matters: a `SUPERSEDES` writes two audit rows (RETIRE + INSERT), a rejected
`CONTRADICTS` writes none. The log is therefore *larger* than the event stream, and that is the
correct trade — the extra rows are exactly the state transitions the event stream does not
record.

## 2. Reconstructions: 1000/1000

Method, and why it is not circular. The reconstruction **folds** `belief_audit` from `tx=1` to
`T`, applying every INSERT/UPDATE/RETIRE in order and keeping the newest per `belief_id`. The
comparison target is `beliefs_table.as_of(T)` — the projection read as "latest audited version
at or before `T`". These are two different algorithms over the same log, so agreement is
evidence the log is replayable, not a tautology.

An earlier version of this probe compared against the **live `beliefs` table**, which is P1's
PATH A — the reading already proven lossy (0/100 at 10k). It scored 0/1000 and the divergence
was in my comparison, not the model. That first run is recorded here because a probe that gets
the comparison wrong has not measured anything, and the corrected run deserves to be
distinguishable from it.

## 3. Adversarial sequences: 5/5

| Case | Verdict | Mechanism |
|---|---|---|
| a. `SUPERSEDE` → `SUPPORTS` (illegal) | **REJECTED** | after supersession no `ACTIVE` row exists, so the `SUPPORTS` has no target: `active_row_exists=False` |
| b. `CONTRADICTS` × 3 in succession | **HANDLED** | one row mutated 3×, projection parity `True` |
| c. out-of-order timestamp | **REJECTED** | `CHECK constraint failed: valid_to >= valid_from` |
| d. colliding `proposition_hash` | **REJECTED** | `UNIQUE constraint failed: beliefs.proposition_hash` (`uq_beliefs_one_active`) |
| e. crash mid-transaction | **HANDLED** | see §4 |

Each rejection is a *specific database constraint*, not a Python-side guard. That distinction
matters for the differential oracle: the Rust implementation must trip the same CHECKs, so the
gate survives a rewrite of the application layer.

## 4. Crash recovery: 100/100

100 rounds: start a writer subprocess, `SIGKILL` it at a varied instant, then
`reconcile.reconcile()` and verify projection parity plus "no audit row without a commit
marker". All 100 passed. One round landed before the writer committed anything — vacuously
healthy, and counted separately in the output rather than being credited as a recovery.

The reason this is 100/100 rather than probabilistic: the write model commits audit +
projection + `commit_log` in one SQLite transaction. There is no window. The test would be more
interesting against a writer that *does* have a window, which is why `crashtest.py` in P10
simulates one explicitly (probe A) rather than relying on timing luck.

## 5. The failure: p99 169.76 ms

Reconstruction cost by method, 200 samples on the same 100k database [VERIFIED]:

| Method | p50 | p99 | Notes |
|---|---|---|---|
| **A. full fold from `tx=0`** | **105.24 ms** | **187.36 ms** | **what the criterion measures** |
| B. `as_of` (indexed SQL) | 318.91 ms | 652.80 ms | read path, not reconstruction |
| C. fold from 10k-tx checkpoint | 13.74 ms | 25.87 ms | diagnostic only, **not the criterion** |

Scaling: 10k p99 was 9.34 ms; 100k p99 is 169.76 ms — **18.2× for 10× the events**. Measured in
the same probe: 10k fold-vs-projection 0/200 mismatches, fold at 10k = 15.7 ms. The curve is
mildly super-linear because the fold's working set grows with the belief count (5.7k → 57k)
as well as with the row count.

**Why C is not a pass.** The criterion says "reconstruct at 1000 random T and measure replay
latency", i.e. method A. Checkpointing changes what is being measured: it reconstructs "from
the nearest snapshot plus a delta" rather than "from the log". Reporting C as the result would
be exactly the redefinition the brief forbids. C is recorded here as evidence that a fix
exists, and the FAIL stands.

**What C's number does establish** — that full-history fold is the wrong primitive at 100k, and
snapshot+delta is ~7× faster at p99. That is a v2.0 architecture finding with a measurement
behind it.

## 6. Scope

PASS on correctness; FAIL on latency. Specifically not measured: γ-decay expiry, `ARCHIVED`/
`PURGED`, resurrection queries, concurrent readers, or any Rust implementation. The 100k corpus
is synthetic with a fixed seed (`20251205`), same generator as the 10k run scaled 10×.

`RESULTS_v2_100k.txt` holds the raw run. Regenerate with
`cd docs/prototypes/P1_bpma && python3 split_replay.py` (≈11 min: 60 s build, ~4 min of
reconstruction, ~7 min of crash rounds).
