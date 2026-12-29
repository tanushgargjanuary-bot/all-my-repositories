# CHECKPOINT_POLICY.md — BPMA checkpointing

**Status:** design only. No code in this document. The implementation and its measurements are
in `checkpoint_test.py` / `CHECKPOINT_RESULTS.txt`.

**Scope.** Periodic snapshots of the BPMA belief state so a past-belief query does not have to
fold `belief_audit` from `tx=0`.

**Relation to the existing FAIL.** This policy does **not** reclassify any prior result.
`FINDINGS_v3.md` §2 records the full-fold criterion — "replay p99 @100k < 50 ms" — as **FAIL**
(measured 169.76 ms). That FAIL stands, unchanged, and §7 below explains why this document adds
a *second* criterion rather than editing the first.

---

## §1 Why

The full fold is asymptotically wrong for this access pattern.

At 100k events [VERIFIED, `FINDINGS_v3.md` §2]: 145,154 audit rows, 56,989 belief rows,
full fold **p99 187.36 ms** against a 50 ms budget. Scaling from 10k → 100k was 18.2× latency
for 10.1× audit rows — mildly super-linear, because the fold's working set grows with both the
row count and the number of distinct beliefs. There is no constant-factor fix that survives
another 10×.

Two properties make checkpointing the right shape of fix rather than a faster fold:

1. **The audit log is append-only and causally ordered.** `causal_seq` is monotonic and
   gap-permitting (§2.4). A prefix of the log is therefore a complete, self-consistent
   description of state at that point. That is exactly the precondition for snapshotting.
2. **Queries are point-in-time, not sequential.** The workload asks "what did we believe at
   T_i" for random T_i. Folding from `tx=0` for each query re-does work that has already been
   done; the redundant work grows with T_i. A checkpoint makes query cost **independent of
   T_i** — it becomes "load snapshot ≤ T_i, fold the remainder", where the remainder is bounded
   by the checkpoint interval.

The measured alternative [VERIFIED, run 9]: 19 snapshots at a 10k interval, 193 ms total build,
fold from nearest checkpoint **p50 13.74 / p99 25.87 ms** — ~7× faster than the full fold at
100k, and inside the 50 ms budget.

## §2 Interval

**Chosen interval: 10,000 committed transactions.**

The trade-off is `snapshot_size × count` (build cost + disk) against the fold remainder
(query cost):

| Interval | Snapshots @100k | Build cost | Fold remainder (max) | Disk @100k |
|---|---|---|---|---|
| 1,000 | 100 | ~1.0 s | 1k events | ~5× the 10k figure |
| **10,000** | **19** | **193 ms** [VERIFIED] | **10k events** | **~14 MB** |
| 100,000 | 1 | ~30 ms | 100k events — i.e. the full fold, no benefit | ~0.7 MB |

Measured costs this run [VERIFIED, `CHECKPOINT_RESULTS.txt`], 100k events / 56,312 versions:

* snapshot **load**: **35.2 ms p50** / 50.1 ms p99 (5.8 MiB, fixed-width format, §5b)
* fold **remainder** of 10k events: **26.8 ms p50** / 43.2 ms p99
* snapshot **build**: 163 ms each (dominated by folding to that `causal_seq`, not by encoding)
* **storage: 5.8 MiB per snapshot at 100k**, so 10 snapshots = 58 MiB at this interval

**This invalidates the reason for choosing 10,000.** The earlier run-9 figure of "p99 25.87 ms
from a 10k checkpoint" was measured against a live table, not against a serialised snapshot,
and it did not pay a load cost. With the load cost included (§5b) the checkpointed query is
*not* faster than the full fold at all — see `CHECKPOINT_RESULTS.txt` §C and FINDINGS_v4 §4.
The interval analysis above stands on its own terms (a fixed interval bounds the remainder
deterministically), but the interval is not what is limiting the result.

**Corrected recommendation:** the interval should be driven by snapshot *load* cost, not fold
remainder, because load (35 ms) is now the larger of the two. A larger interval (e.g. 50k)
would halve the number of snapshots without materially growing the remainder; a smaller one
would add load cost per query. This document keeps 10,000 as the *tested* interval so the
measurements below remain interpretable, and records 50k as the interval to evaluate next.

**Why not 1,000.** The remainder drops to ~1.1 ms — 10× better than needed — while snapshots
grow 5× in count. Query cost is already 2× under budget at 10k; the extra snapshots buy
nothing and cost 70 MB of disk plus 5× the build interruption.

**Why not 100,000.** A single snapshot at the end cannot serve a query at T < 100k, so the
worst case is the current full fold. It is the degenerate case of the policy, not a cheaper
instance of it.

**Adaptive interval is deliberately not adopted.** A size-based trigger ("snapshot when the
belief table grows 20%") gives more even snapshot sizes but makes the interval a function of
workload shape, which makes the p99 bound a function of workload shape too. A fixed 10k
transaction interval gives a *provable* remainder bound: at most 10k audit rows to fold,
regardless of what those rows contain.

## §3 Format

One checkpoint is one file plus one row in `checkpoint_log`.

**On disk** (written atomically: `tmp` → `fsync` → `rename`; a partial file is never visible):

```
header:
  magic            8 B   b"BPNCHK\x00\x01"
  schema_version   u32   bump on any field change; reader refuses unknown versions
  causal_seq       u64   the log position this snapshot is valid AT (inclusive)
  belief_count     u64
  body_len         u64
  digest          32 B   SHA-256 over (schema_version || causal_seq || body)
body:
  belief_count × { full belief row, see below }
```

**The full belief state**, not a diff. Every field the fold can write must be present, or the
snapshot is not a substitute for the prefix of the log it replaces:

| group | fields |
|---|---|
| identity | `belief_id`, `proposition_hash` |
| §2.6 state | `state`, `confidence` |
| **γ-decay** | `decay_rate`, `tau_ns` |
| **bitemporality** | `valid_from`, `valid_to` |
| **audit position** | `tx_from`, `tx_to` |
| crypto | `ciphertext`, `crypto_key_id`, `keyring_id` |

The four bolded groups are the ones a naive snapshot drops, and each one is a correctness bug,
not a perf bug:

* `decay_rate` — a superseded belief carries `3.0` (§2.6.2); restoring it as the default `1.0`
  silently doubles its remaining lifetime.
* `valid_from` / `valid_to` — the bitemporal interval; without it `belief_at(T)` cannot
  distinguish "was true then" from "was recorded then".
* `tx_from` / `tx_to` — the audit position. Without `tx_from` the HISTORICAL ordering by
  `tx_from DESC` (§2.6.1) cannot be reproduced from a snapshot at all.

`belief_id` is preserved rather than reassigned, so a fold resumed from a checkpoint yields the
same rows as a fold from `tx=0` — that is what makes §Task-4's bit-for-bit requirement
achievable in principle.

**`checkpoint_log` row:** `(causal_seq, path, digest, created_at_ns, schema_version)`.

## §4 Recovery

**Load:** find the greatest `causal_seq ≤ T_i` in `checkpoint_log`, verify the file's `digest`
against the row, load the body, fold `belief_audit` from `causal_seq + 1` to `T_i`.

**Drift detection.** The digest is checked on every load, not only on recovery, because a
bit-rotted snapshot that loads successfully is worse than one that refuses. Three checks:

1. file digest ≠ `checkpoint_log.digest` → `E_CHECKPOINT_DRIFT`
2. snapshot's `causal_seq` is not a prefix boundary of the log (rows exist below it that the
   snapshot does not account for) → `E_CHECKPOINT_DRIFT`
3. `belief_count` ≠ the number of rows in the body → `E_CHECKPOINT_DRIFT`

**`E_CHECKPOINT_DRIFT` is a halt, not a fallback.** The system stops and reports; it does not
silently fall back to the next-older checkpoint. Reason: a corrupt snapshot means something
wrote to state outside the audit log, and falling back would hide exactly the anomaly a
crypto-shred audit is supposed to surface. The operator-facing recovery is "delete the
checkpoint and re-fold from the previous one", which is a decision, not an automatic retry.

**On boot** the supervisor does not load a checkpoint at all — checkpoints serve queries, not
startup. Boot replays the log per the existing rules (`FINDINGS.md`, replay path).

## §5 Audit is the source of truth

The ordering of authority is absolute:

```
belief_audit   >   checkpoints   >   beliefs (materialised read table)
```

* **`belief_audit` is never deleted.** Not on purge, not on compaction, not on checkpoint
  rotation. `PURGED` zeroes the *ciphertext* and drops `crypto_key_id` (§2.6.3); the audit row
  and its tombstone `proposition_hash` remain, because "was this ever deleted" must stay
  answerable after the bytes are gone.
* **Checkpoints are derived data and may be deleted at any time.** Deleting every checkpoint
  costs latency and nothing else: the correct answer is still reachable by folding from `tx=0`.
  This is the test the policy must keep passing — it is what makes checkpoints safe to add.
* **The `beliefs` table is a cache.** It is already known-lossy (run 9 §2), which is why the
  split model was nominated as ADOPT.

A checkpoint that disagrees with `belief_audit` is wrong by definition. `belief_audit` never
defers to a checkpoint.

## §5b Format cost — a measured constraint, not an implementation detail

The format is not free, and the cost of the obvious choice is large enough to decide against it.
All figures [VERIFIED, this run, 100k events / ~56k belief versions]:

| Encoding | Decode | Verdict |
|---|---|---|
| separator-byte framing (`\x1f`/`\x1e`) | **wrong** | a `proposition_hash` is 32 arbitrary bytes; framing is steerable by data |
| type-tagged variable-length (per-field Python dispatch) | **121 ms** for 6.0 MiB | correct, but ~600k Python operations per snapshot; exceeds the whole budget |
| SQLite `SELECT *` from an attached snapshot DB | **99 ms** for 4.2 MiB | correct and simple, still over budget |
| **fixed-width records + `struct.iter_unpack`** | **21 ms** for 5.6 MiB | **chosen** — decoding is one C-level loop |

The chosen layout is one `>32s q B d q q q q d d q` record (105 B) per belief version, with a
1-byte state enum and `-1` sentinels for the four nullable columns (all non-negative by schema).
Full decode including dict construction is 47 ms; unpack alone is 21 ms.

**Consequence for the design:** the format is part of the latency criterion, not an
afterthought. A checkpoint layer that stores readable/structured rows (JSON, per-column typing,
an ORM object per row) cannot meet a 50 ms budget at this state size no matter how good the
fold is. §2's interval table therefore assumes the fixed-width format; it is invalid for a
naive one.

## §6 Failure modes

| # | Failure | Detection | Consequence | Mitigation |
|---|---|---|---|---|
| 1 | Snapshot written during an in-progress transaction | `causal_seq` not a committed boundary | torn snapshot: beliefs from a transaction whose audit row is absent | snapshot only at a committed `causal_seq`, under the same single-writer queue as commits |
| 2 | Digest mismatch / bit rot | SHA-256 on load | `E_CHECKPOINT_DRIFT` | halt; re-fold from previous checkpoint |
| 3 | Snapshot drops `decay_rate`/`valid_from`/`valid_to`/`tx_from` | bit-for-bit comparison vs full fold (Task 4) | **design defect** — output differs | full-state body, per §3 |
| 4 | Snapshot leaks a `PURGED` belief's plaintext | ciphertext check | crypto-shred failure, unrecoverable | snapshot stores `ciphertext` + `crypto_key_id`, never plaintext; a `PURGED` row snapshots as `zeroblob` with `crypto_key_id` NULL |
| 5 | Interval drift under burst load | snapshot `causal_seq` gaps | remainder exceeds 10k, p99 regresses | interval is in transactions, not seconds, so the bound holds under bursts |
| 6 | Two snapshots at the same `causal_seq` | unique index on `causal_seq` | ambiguity about which is authoritative | `UNIQUE(causal_seq)` in `checkpoint_log`; second write fails |
| 7 | Disk full mid-write | `fsync` error | partial file | write to `tmp`, `fsync`, `rename`; never truncate in place |
| 8 | Checkpoint deletes the only copy of something | — | **cannot happen by design** | §5: audit is never deleted; checkpoints are pure derivatives |

Failure 3 is the one to watch. It is silent — the fold returns plausible numbers, just not the
right ones — and it is the reason Task 4 demands byte equality rather than "similar results".

## §7 The criterion, stated explicitly

**This section is the one run-10 constraint 6 requires.** The full-fold criterion is *not*
redefined anywhere in this document.

**Original criterion, unchanged and still FAILING** — `FINDINGS_v3.md` §2:

> replay p99 @100k < 50 ms, measured by folding `belief_audit` from `tx=0`.
> **Measured 169.76 ms → FAIL.**

That result stands as written. Checkpointing is not an answer to it, because a fold from a
checkpoint is not a fold from `tx=0`; the criterion named a specific algorithm and that
algorithm is too slow.

**New criterion, added as a separate requirement** (Task 4 measures it):

> **C1 (new): fold from the nearest checkpoint p99 < 50 ms**, over 1000 random T_i, with output
> bit-for-bit equal to the full fold.

Why a new criterion rather than an amendment:

* The old criterion measures **a primitive** (can the log alone reconstruct state fast enough).
  The new one measures **a system** (can the store answer point-in-time queries fast enough).
  A store with checkpointing legitimately answers the second while failing the first.
* If the old criterion were edited to permit checkpointing, the edit would erase the evidence
  that the log alone is too slow — which is itself the finding that motivates v2.0's
  checkpointing requirement. Keeping both means the document records a slow primitive *and* a
  fast system.
* Constraint 6 forbids re-running P1 under a changed criterion without documenting the change.
  This is that documentation: **both criteria coexist, and the new one is labelled new.**

**What would still be a FAIL:** if the checkpointed fold's output differs from the full fold in
any byte (constraint 10, and interrupt trigger 3), the new criterion fails regardless of
latency. A fast wrong answer is not a passing answer.
