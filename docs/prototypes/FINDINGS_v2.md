# ULTRON v2.0 — ambition probe findings

Session: 2026-12-05, run 8. Blueprint **v1.4.1 frozen** (`352741f5…aec03`), unchanged by this
session [VERIFIED]. `TASKS/` unchanged. No v1.4.2, no v1.5, no v2.0 draft.

Environment: `Linux 6.1.158+`, Landlock ABI 2, `python3` 3.11.2 (sqlite 3.40.1), `gcc` 12.2.
**Absent:** `cargo`, `rustc`, `protoc`, `clang`, `lean`, `lake`, `elan`, `bpftime`, `sqlite3`
CLI. `pypi.org` reachable (HTTP 200); `crates.io`, `static.rust-lang.org` → 000.

---

## §1 Summary

| Prototype | Result | Lede finding |
|---|---|---|
| **P1 BPMA** | **PASS (100/100)** | A mutable table reconstructs bit-identically **only with an append-only audit trail**. Without it: 0/100. The rescue is a log — so BPMA is a log. |
| **P2 SpecGuard** | **NOT RUN** | Lean absent. Probe written and its NOT-RUN path executed (exit 3). Gate 0's real limit is modellability, not proving power. |
| **P3 bpftime** | **NOT RUN** | bpftime + clang absent. `target.c` (the control) builds and runs; probe exits 3 honestly. |
| **P4 Landlock6** | **NOT RUN** | Kernel 6.1 < 6.12. Probe compiles, aborts with `PREREQ MISSING` at ABI 2. |
| **P5 SurrealDB** | **NOT RUN** | cargo absent. Benchmark source written; query mismatch flagged for first run. |
| **P6 Lean stability** | **NOT RUN** | Lean absent. Model + proof sketch written; `converges` deliberately `sorry`. |

**1 of 6 runnable prototypes ran, and it produced a decision-relevant result.** The other
five are blocked on toolchains or a kernel, all named above — not on effort.

---

## §2 P1 detail — does a mutable table reconstruct bit-identically?

**Two answers, and the gap between them is the finding.**

| Reading of "snapshot the table at T" | Identical / 100 |
|---|---|
| **PATH A** — live `beliefs`, filter `tx_from <= T`, project `tx_to` back | **0** |
| **PATH B** — `beliefs` + its own append-only `belief_audit` | **100** |

Replay from the event log alone: **p50 3.38 ms, p99 9.34 ms** at 10,000 events [VERIFIED].
Speed was never the issue; the 500 ms criterion is met by ~54×.

**The specific divergence (PATH A, T=214, first row):**

```
state:      log='ACTIVE'      table='SUPERSEDED'
valid_to:   log=None          table=1700083564423835252
decay_rate: log=1.0           table=3.0
```

**The layer is the mutable table, not the log.** The log replay independently reproduces the
state at T=214 that the table can no longer describe. Cause: retirement is a destructive
`UPDATE` — `SET state='SUPERSEDED', valid_to=?, tx_to=?, decay_rate=decay_rate*3.0` — so the
row's prior `state`, `valid_to` and `decay_rate` cease to exist at commit 408. 5,351 of 5,851
rows (91%) are retired; each one has overwritten its own past.

**PATH B passes because it is a log.** `belief_audit` appends one row per mutation; reading the
newest row with `tx <= T` gives the state at `T` with no inference. That is an append-only
event stream wearing a table's clothes. **Conclusion: BPMA is not an alternative to an
append-only log; it is one.**

### Does v2.0 replace the beliefs table with BPMA?

Not as posed. The useful reframing: keep `beliefs` as the **read model** (fast `CURRENT`
queries, `uq_beliefs_one_active` enforcing well-definedness) and add `belief_audit` as the
**write-side log**. That is CQRS with an explicit event history, costs one insert per mutation,
and makes every past state reconstructible at ~9 ms p99 for 10k events — measured, not
estimated.

### Schema defect found on the way (not a blocker)

`bald_pending` is `REAL` but stores a ns timestamp, and has no `tx_from`/`tx_to`:

```
ts 1700000000123456789  ->  as float64: 1700000000123456768  (error -21 ns, 2^53 exceeded)
```

Every real timestamp is above 2^53 ns. Any gate comparing `bald_pending` for equality will
fail intermittently. Fix is `INTEGER` ns or a versioned companion column — a v2.0 schema item,
**not** a `TASKS/001` blocker.

---

## §3 P2 detail — is SpecGuard Gate 0 feasible?

**NOT RUN.** `lake --version` → not found; probe exits 3 with the install command, verified
here [VERIFIED]. Nothing about Lean's capability was learned.

What *was* learned, by writing the probe:

* A Gate 0 needs a **bridge theorem** (`conflicting → ¬ jointlySatisfiable`), or its proofs are
  about a definition nothing consumes.
* It needs a **harness self-test** (a trivially contradictory pair) to separate "machinery
  works" from "ULTRON benefits". The brief's criterion ("1 of 3 certifies") would be satisfied
  by the self-test alone — that is a criterion defect, flagged in
  `P2_specguard/FINDINGS.md`.
* Its coverage is bounded by **modellability**: `SUPPORTS` monotonicity is formalisable;
  "stdin echo within 50 ms" (§5.1 gate 1) is not, without modelling the process, the ring and
  the clock.

**Proposed Gate 0 position, if adopted:** between task acceptance and first line of code,
emitting `CERTIFIED_CONFLICT` (stop) / `CERTIFIED_COMPATIBLE` (proceed) / `INCONCLUSIVE`
(proceed, pair tagged for later traceability). Eligible intents: §2.6 operators, §2.4 schema
constraints, §4.1 canonical-serialisation properties. Timing/syscall/sandbox behaviour is out
of scope.

---

## §4 P3 detail — is T1.5 real and root-free?

**NOT RUN.** `command -v bpftime` → nothing; `clang` absent. The control program builds and
prints `1000` [VERIFIED], so the target half is ready.

What writing the probe established:

* The assertion surface is sound: `g_counter` on stdout plus a `fired` counter map separates
  "hook ran" from "hook modified memory".
* **The brief's p99 < 1 µs criterion cannot be measured by `bpftime run`.** A single run
  measures process startup. Measuring per-uprobe p99 needs 1000 invocations inside one hooked
  process. The probe refuses to emit a latency number and says why.
* **The security interaction is the real v2.0 question**, and P3 does not answer it:
  `bpf_probe_write_user` is precisely the memory-mutation primitive §2.5's Landlock/seccomp
  stack exists to constrain. T1.5 must be a supervisor-only capability, never one a sandboxed
  worker can aim at another process.

**Proposed T1.5 position, if adopted:** between T1 (LLDB/ptrace, Yama-dependent) and T2 (kernel
eBPF, `CAP_BPF`), as the default **observation** tier — attractive exactly because it avoids
ptrace-stop semantics and kernel privilege.

---

## §5 v2.0 candidate recommendations

| Candidate | Verdict | Reason |
|---|---|---|
| **Adopt BPMA?** | **ADOPT, reframed** | P1: 100/100 only with an append-only audit trail; 0/100 without. Adopt the *split* (log as write model, `beliefs` as read model), not "a mutable table that magically reconstructs". |
| **Adopt SpecGuard Gate 0?** | **PENDING P2** | Not run. Design is sound and bounded to modellable intents; value unproven. |
| **Adopt T1.5 (bpftime)?** | **PENDING P3** | Not run. Mechanism unattested; the confinement question (supervisor-only) must be answered before adoption regardless. |
| **Raise kernel floor to 6.12?** | **PENDING P4** | Not run. ABI 6 adds abstract-socket and signal scoping that §2.5 does not currently claim — a scope addition, not a fix. |
| **Replace SQLite with SurrealDB?** | **PENDING P5**, leaning **no** | Traversal p99 is the only upside; the cost is re-deriving single-writer serialisation, `VACUUM INTO` compaction (C8) and gate-15 schema checks. P4's graph is also not the real access pattern. |
| **Add Lean stability theorem?** | **PENDING P6**, leaning **no** | The arithmetic lemma is easy; the modelling obligation ("the Rust acceptance rule refines `step`") is the work, and a toy-model proof is exactly the vacuity §5.5 Gate 1b guards against. |

---

## §6 Explicit non-findings

What this session did **not** learn, stated so it cannot be overclaimed later:

1. **Nothing about Lean, either prototype.** No proof was attempted, none was checked. P2 and
   P6 report NOT RUN with the exact missing binary.
2. **Nothing about bpftime.** No hook was compiled or attached; `clang` is absent, so even the
   BPF object could not be produced.
3. **Nothing about Landlock ABI 6.** The probe stops at `PREREQ MISSING` on ABI 2. The
   abstract-socket and signal-scoping claims are from the kernel's documented ABI, not measured.
4. **Nothing about SurrealDB or any database comparison.** No benchmark ran.
5. **P1's PASS is over a synthetic corpus.** 10,000 events, four operators, no `EXPIRED`
   transition, no γ-decay evaluation, no `ARCHIVED`/`PURGED`, no resurrection query, no
   concurrent writers. It does not validate §2.6 as a whole.
6. **P1 models the §2.6 operators in Python.** If the Rust memory worker implements
   `CONTRADICTS` or `SUPERSEDES` differently, P1 says nothing about it.
7. **No production performance claims.** P1's 9.34 ms p99 is Python doing a 10k-event fold, not
   Rust doing a 1M-belief query. §5.3's 10 ms p99 target is untouched.
8. **Three probe failures of my own were fixed during P1** (a `CAUSES` row-loss, a duplicated
   function definition, a missing `tx_to` in the audit schema). All three were probe bugs, not
   findings; `RESULTS.txt` is from the corrected run, and the intermediate failures are not
   presented as evidence.

---

## §7 What to do next

Human actions, in order:

1. Merge these findings. Nothing is committed by the agent.
2. On a host satisfying `PREREQUISITES.md`: re-run P2, P3, P5, P6; P4 needs kernel 6.12+.
3. Decide which candidates become v2.0 scope. Only P1 has evidence today.
4. `TASKS/001` is unchanged and still blocked on `cargo` alone.
