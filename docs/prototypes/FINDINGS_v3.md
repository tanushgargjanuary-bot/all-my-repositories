# ULTRON v2.0 — consolidated scope nomination

Session: 2026-12-05, run 9. Blueprint **v1.4.1 frozen** (`352741f5…aec03`) [VERIFIED].
`TASKS/` unchanged (17 files). No v1.4.2, no v1.5, no v2.0 draft.

Artifacts: `P10_reference/` (FINDINGS.md, GATE_RESULTS.json, run_gates.py, crashtest.py) ·
`P1_bpma/FINDINGS_v2_100k.md`, `split_replay.py`, `RESULTS_v2_100k.txt`.

---

## §1 P10 — reference orchestrator against the split model

**9 PASS, 0 FAIL, 2 NOT RUN. Split-model reconcile: PASS.**

| Gate | Result | Gate | Result |
|---|---|---|---|
| 1 stdin echo spine | PASS | 7 100 SIGKILLs | PASS |
| 1 timing (≤50 ms) | NOT RUN | 8 Landlock | NOT RUN |
| 2 SQLite monotonic | PASS | 9 heartbeat timeout | PASS |
| 3 restart <200 ms | PASS | 10 canonical parity | NOT RUN |
| 4 remote-content deny | PASS | 15 crypto-shred schema | PASS |
| 5 stale nonce | PASS | | |
| 6 pre_state_hash | PASS | | |

Split-model crash test (the real PASS criterion), 3/3: projection drift repaired (5 rows),
projection deleted → rebuilt **byte-identical** (`294d57fdcea81785`), torn commit **refused**
rather than repaired. Verdicts identical across 3 consecutive runs.

### Differential-oracle assessment (abridged; full table in P10 FINDINGS §4)

**Caught by the reference:** wrong denial codes (it caught a real `DENY_`/`DENIAL_` typo),
nonce replay after restart, `causal_seq` monotonicity, restart latency and zombie leaks,
heartbeat-without-reap, `SUPERSEDE` implemented as in-place UPDATE, `PURGED` rejected by a
CHECK, absent-vs-empty canonical collapse.

**Missed by the reference:** anything about the security boundary — sandbox (gate 8 NOT RUN),
`connect(2)`/ADDFD semantics, real Ed25519 properties, protobuf wire compatibility, ring
performance, and replay latency at scale (which P1@100k shows **fails**).

**Specificity: HIGH for Phase 1 control flow, NIL for the security boundary.**

---

## §2 P1@100k — does the split model hold at scale?

**Correctness: yes. Latency: no.**

| Criterion | Target | Measured |
|---|---|---|
| reconstructions | 1000/1000 | **1000/1000** [VERIFIED] |
| adversarial | all rejected/handled | **5/5** [VERIFIED] |
| crash recovery | 100/100 | **100/100** [VERIFIED] |
| replay p99 @100k | < 50 ms | **169.76 ms** [VERIFIED] — **FAIL** |

Scaling curve, 10k → 100k:

| | 10k (prior) | 100k (this run) | factor |
|---|---|---|---|
| p99 | 9.34 ms | 169.76 ms | 18.2× for 10× events |
| audit rows | 14,419 | 145,154 | 10.1× |
| belief rows | 5,851 | 56,989 | 9.7× |

Mildly super-linear, because the fold's working set grows with both row count and belief count.

**The failure is in the reconstruction primitive, and there is a measured alternative:**
full fold from `tx=0` → 187 ms p99; fold from a 10k-tx checkpoint → **25.9 ms p99** (19
snapshots cost 193 ms to build). That is ~7× faster and would clear the target — but the
criterion measured the former, so the FAIL stands. Checkpointing is a v2.0 design change, not a
redefinition of this test.

Adversarial results are the part worth trusting for Rust: every rejection came from a **database
constraint** (`CHECK valid_to >= valid_from`, `UNIQUE proposition_hash`), not an application
guard, so the assertions survive a rewrite of the application layer.

---

## §3 v2.0 candidate nomination

### 3.1 Split model (write `belief_audit` / read `beliefs`) — **ADOPT**

Evidence: 1000/1000 at 100k, 100/100 crash recovery, torn commits detected rather than blessed.
The v1.4.1 `beliefs` table alone reconstructs **0/100** (P1) and cannot be repaired after a
retirement UPDATE. The cost is 1.45 audit rows per event and one extra insert per mutation;
the benefit is that history is a first-class artifact rather than a side effect.

Condition attached: **adopt it with checkpointing**. Full-history fold misses the 50 ms target
at 100k by 3.4×; snapshot-plus-delta meets it by 1.9×. Adopting the split model without a
snapshot policy would adopt a measured latency regression.

### 3.2 Replayable Cedar decisions (`{intent_hash, policy_hash, decision}` in the audit log) — **RECOMMEND**

Reasoning from what the reference already proved rather than from new measurement:

* `policy_hash` is already computed per evaluation (`cedar_stub.policy_hash`) and stored on the
  `ToolCall`. Persisting it is one column, not a subsystem.
* Gate 4 shows the decision path is inspectable: the denial reason and the matched forbid are
  both available at the decision point, and the reference records the reason in `events` today.
* The hard part is `provenance` and `context` at replay time, not the hash. A decision record
  without the inputs cannot be re-evaluated — only verified. §4.1's `DENIAL_PROOF_POLICY_HASH_MISMATCH`
  code exists for exactly the verification case.

**Recommend-scope:** store `{intent_hash, policy_hash, decision, matched_rule, denial_reason}`
and verify rather than re-evaluate. Do **not** claim "replayable decisions" in the stronger
sense (re-running policy on stored inputs) — that needs the provenance graph, and P10's
`context` is a dict this reference invented.

### 3.3 Audit certificate (signed bundle from §3.2) — **DEFER**

Deferring on a specific gap, not on effort:

* The `events` chain in the reference is **not hash-linked**. `causal_seq` is monotonic, but
  there is no `prev_hash`, so a certificate over it would attest to order without attesting to
  completeness — a truncated tail would verify clean.
* P10's signatures are HMAC (`STUB — interface only, not crypto`). A certificate signed with a
  stub proves nothing about provenance, and the differential oracle cannot catch a wrong
  signature because gate 1's signature check is a stub-round-trip.
* Precondition before this can be recommended: hash-linked `events` (`prev_hash`), real
  Ed25519 (TASKS/006), and a defined truncation story.

Deferred, **not rejected** — the split model makes it cheap later, since the audit log is
already append-only and ordered.

---

## §4 Deferred from prior rounds (unchanged, no re-runs)

| Prototype | Status | Blocker |
|---|---|---|
| P2 SpecGuard Gate 0 | PENDING P2 | Lean 4 (`lake`) absent |
| P3 T1.5 bpftime | PENDING P3 | bpftime absent, `clang` absent |
| P4 Landlock ABI 6 | PENDING P4 | kernel 6.12+ (this host: 6.1, **ABI 2**) |
| P5 SurrealDB | PENDING P5, prior lean **no** | `cargo` absent |
| P6 Lean stability | PENDING P6, prior lean **no** | Lean 4 absent |

Per constraint 5 these were not re-run and no new numbers are claimed for them.

---

## §5 Non-findings

1. **No claim about the Rust implementation.** Every "PASS" here is Python. Gate 1's echo path
   is a `os.pipe`, not the §2.2 ring.
2. **No security claim.** Gate 8 and gate 10 are NOT RUN. Nothing in this session tests
   sandboxing, seccomp, or real signatures. The HMAC stub explicitly is not crypto.
3. **P1@100k's 1000/1000 is over a synthetic corpus.** Seed 20251205, four operators, no
   γ-decay expiry, no `ARCHIVED`/`PURGED`, no resurrection, no concurrent readers.
4. **The 10k→100k comparison is cross-schema.** The 10k figure came from P1's bespoke schema
   (`replay.py`); the 100k figure used P10's schema with an `op` column and `commit_log`. The
   scaling factor is indicative, not a controlled experiment. Within this session the 10k point
   was re-measured on the P10 schema (fold 15.7 ms, 0/200 mismatches), which is the fairer
   comparison and still super-linear.
5. **`rest_for_one` is not implemented** despite being a constructor parameter. The DAG planner
   handles chains only. Neither is exercised by a gate or claimed as working.
6. **No claim that §4.3 is wrong.** Finding that §4.3 has no `file.*` permit is a statement
   about what the policy bundle contains, not a proof it should contain one.
7. **Five of my own bugs were fixed during P10 development** (tx derivation, thread affinity,
   nonce rehydration, missing permit, `DENY_`/`DENIAL_` prefix) and one in P1@100k's
   comparison method (comparing against the live table — PATH A). All are logged in the
   respective FINDINGS; none is presented as a finding about ULTRON.

---

## §6 Phase 3 tracker items (carried forward)

| Item | Source | Status |
|---|---|---|
| `bald_pending REAL` cannot hold ns timestamps (21 ns lost above 2^53); no version bound | P1 §4 | **open** — P10's schema uses `bald_pending_ns INTEGER` as the fix, still unscheduled for v1.4.1 |
| `events` not hash-linked → certificate cannot attest completeness | this session §3.3 | **new** — precondition for 3.3 |
| §4.3 has no `file.*` permit → effectuation unusable under the current bundle | this session §2 item 3 | **new, blueprint question** |
| Nonce store must be rehydrated on boot or replay defence fails open | this session §2 item 4 | **new, design requirement** — §2.7 says "session-scoped" but does not say the session survives restart |
| Full-history fold misses 50 ms at 100k; checkpointing needed | this session §2 | **new, v2.0 scope** |

---

## §7 Blueprint amendment candidates for v2.0 (nomination list only)

Not a draft. Each is a candidate for the human to accept or reject.

1. **§2.4** — split `beliefs` into `beliefs` (read model) + `belief_audit` (write model), with
   `commit_log` as the torn-commit marker.
2. **§2.4** — `bald_pending` → `bald_pending_ns INTEGER`, and decide whether it gets a version
   bound (it currently has none).
3. **§2.7** — state explicitly that the nonce store is rehydrated from `events` at boot, so
   "session-scoped" survives a restart.
4. **§4.3** — decide whether the policy bundle should contain a `file.*` permit at all, and if
   so, its scope. Currently absent, which makes gate 4's control case untestable.
5. **§5.1 gate 15** — widen from schema shape to schema + `commit_log` presence? (Only if
   amendment 1 lands; gate 15 is correct as written for v1.4.1.)
6. **§2.6.3** — the P3-1 touch-up already logged in `docs/AUDIT.v1.4.1.blockers.md`:
   anchor the `E_KEYRING_UNAVAILABLE` behaviour at "§2.5 startup preflight".
7. **§5.1 gate 10** — define the Rust-side dump format for canonical parity, since the Python
   reference cannot produce a prost-compatible dump.

---

## §8 Next

1. Human reviews §3 (nominations). Only 3.1 has measurement behind it; 3.2 has reasoning,
   3.3 is deferred on a named gap.
2. The split model is a v2.0 candidate, **not** a v1.4.1 amendment — `TASKS/001–015` are
   unchanged and remain blocked on `cargo` alone.
3. Before any of the deferred prototypes can move, a host needs: kernel 6.7+ (gate 8/11),
   `cargo`, `clang`, and for P2/P6, Lean 4.
