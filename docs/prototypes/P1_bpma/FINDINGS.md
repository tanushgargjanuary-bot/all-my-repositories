# P1 — BPMA memory replay: does a mutable beliefs table reconstruct past state bit-identically?

**Result: PASS (strongest reading) / FAIL (naive reading).** Both readings were run; the
distinction between them is the actual finding. 10,000 events, 100 sampled commits, byte-level
comparison. Raw output: `RESULTS.txt`. Probe: `replay.py` (python3 + sqlite only, no deps).

---

## 1. The measurement

Both stores received the same 10,000 events in the same order:

```
events              10000  [('SUPPORTS', 3000), ('SUPERSEDES', 2000), ('CONTRADICTS', 2000), ('CAUSES', 3000)]
sampled commits     100 of 1..10000
sqlite / python     3.40.1 / 3.11.2
```

State at each sampled commit `T` was read two ways and compared against a from-scratch replay
of `event_log[0..T]` using the §2.6 operators:

| Reading | What it is | Identical |
|---|---|---|
| **PATH A** | live `beliefs` table, rows filtered to `tx_from <= T`, `tx_to` projected back | **0/100** |
| **PATH B** | `beliefs` table + its own append-only `belief_audit` trail | **100/100** |

Replay latency from the log alone: **p50 3.38 ms, p99 9.34 ms** [VERIFIED] — three orders of
magnitude under the 500 ms criterion. **Speed was never the problem.**

Digest cross-check (sha256 over canonical record bytes, sorted) — PATH B reproduces the log's
digest exactly:

```
T=  214 log c4e47ae4eb22…  A 960adf5110e4…  B c4e47ae4eb22…
T=  259 log c412569c526e…  A 1fbb07139326…  B c412569c526e…
T=  299 log 1b30c0326237…  A 55f36a431485…  B 1b30c0326237…
```

## 2. Why PATH A fails — and it is not a bug in the probe

PATH A is the honest reading of "snapshot the mutable table at T_i". It fails on **all 100**
commits, and the first divergence is a single row:

```
T=214
  field differs: state:      log='ACTIVE'     table='SUPERSEDED'
  field differs: valid_to:   log=None         table=1700083564423835252
  field differs: decay_rate: log=1.0          table=3.0
```

The cause is structural, not incidental. **Retirement is destructive.** When a belief is
superseded, the writer executes

```sql
UPDATE beliefs SET state='SUPERSEDED', valid_to=?, tx_to=?, decay_rate=decay_rate*3.0 WHERE id=?
```

and the row's previous `state`, `valid_to` and `decay_rate` cease to exist anywhere. A row
born at `tx_from=151` was `ACTIVE`, `valid_to=NULL`, `decay_rate=1.0` for every commit in
`[151, 407]`; at commit 408 it became `SUPERSEDED` with `valid_to` and `decay_rate=3.0`. After
that UPDATE, no query over `beliefs` can say what the row looked like at commit 300. The
information is gone, not merely filtered.

Scale on this run: **5,851 belief rows, of which 5,351 are retired** — 91% of the table's
history has been overwritten in place.

## 3. Why PATH B works — and what that actually proves

PATH B adds `belief_audit(tx, belief_id, state, confidence, valid_from, valid_to, tx_from,
tx_to, decay_rate, bald_pending, source_event_id)` and appends one row per mutation. Reading
the newest audit row with `tx <= T` gives the state at `T` directly — 2,607 fewer rows than the
event log for the same period (10,000 events → 14,419 audit rows over the whole run, but only
7,198 visible at T=5,000 vs 19,600 belief-row-versions the log fold produces).

**This is not evidence that a mutable table suffices. It is evidence that an append-only log
suffices — twice.** The rescue mechanism for the mutable table *is* an append-only log. BPMA
is therefore not competing with an append-only design; PATH B is one.

That is the decision-relevant sentence for v2.0: **if the goal is bit-identical reconstruction,
the log is required. Whether you call the log "the table" or "the audit trail" is naming.**

## 4. A schema defect the probe surfaced (independent of the BPMA question)

`bald_pending` is declared `REAL` in §2.4 but stores a timestamp. Measured:

```
ts                1700000000123456789
as float64 stored 1700000000123456768
error             -21 ns
exact?            False        (2^53 = 9007199254740992, ts > 2^53)
```

Every value above 2^53 ns (≈104 days of epoch time, i.e. every real timestamp) loses
precision, and `bald_pending` has **no `tx_from`/`tx_to`** — it is a mutable scalar on a
bitemporal table, so an overwrite destroys the prior value with no version to recover it. 347
rows had it set at the end of this run. Nothing in §2.6 makes the loss visible; a 21 ns error
is invisible in a 24 h confirmation window, but it is not "bit-identical", and a gate that
compares `bald_pending` for equality will fail intermittently once per ~10⁷ writes.

Recommendation for v2.0 (not v1.4.2 — this does not block `TASKS/001`): make it `INTEGER` ns,
or give it a versioned companion column. **Not a blocker.**

## 5. Did the probe cheat? (negative controls)

The brief warns that a pass can be fake. Three controls were run:

1. **Mutation detection.** A 1-ULP change to `confidence` (0.5 → 0.5+2⁻⁵²) changes bytes at
   record offset 47, inside the confidence field. The comparator is byte-level, not `dict ==`.
2. **Empty-vs-absent.** `valid_to`/`tx_to` `NULL` is encoded as `-1` in a fixed-width slot, so
   `None` and `0` cannot compare equal by accident.
3. **Digest independence.** Equality is asserted twice: record-by-record, and by sha256 over
   the sorted serialisation. A comparison loop that silently skipped rows would still produce
   matching digests only by coincidence.

**What a pass cannot hide**: the corpus is synthetic. It exercises the four §2.6 operators in
the requested proportions, but it contains no `EXPIRED` transition, no γ-decay evaluation, no
`ARCHIVED`/`PURGED`, and no resurrection query. PATH B's 100/100 is over the operators listed
below, not over the whole of §2.6.

## 6. Scope of the claim

PASS covers, exactly:

* 10,000 synthetic events, seed 20251205, the four operators as implemented here
* bitemporal rows with `valid_to`/`tx_to` retirement
* 100 sampled commits, byte-identical under PATH B, 0 under PATH A

Not covered: γ-decay expiry (`score < 0.1`), `SUPERSEDED` resurrection, `PURGED`/crypto-shred
interaction, concurrent writers (there is one writer by construction in §2.4, so this is out of
scope rather than untested), or any Rust implementation. `replay.py` is a model of the §2.6
operators, not the operators themselves — if the real memory worker implements `CONTRADICTS`
differently, this probe says nothing about it.

## 7. Reproduce

```
cd docs/prototypes/P1_bpma && python3 replay.py     # writes RESULTS.txt, exit 0 on PASS
```

`beliefs_table.sqlite` (2.3 MB) and `event_log.sqlite` (676 KB) are generated artifacts and are
gitignored; the script recreates both from seed 20251205 on every run.
