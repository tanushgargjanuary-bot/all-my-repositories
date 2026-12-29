# P10 — Python reference orchestrator against the split model

**Gate results: 9 PASS, 0 FAIL, 2 NOT RUN.** Split-model reconcile: **PASS**.
The gate count is *not* the result — §4's differential-oracle assessment is.

Reference implementation: 14 modules + 11 gate tests, Python 3.11 stdlib only.
Run: `python3 run_gates.py` (≈4 s) · `python3 crashtest.py` (split model) ·
Raw per-gate JSON: `GATE_RESULTS.json`.

---

## §1 Gate results

| Gate | Criterion (§5.1) | Result | Evidence |
|---|---|---|---|
| 1 | stdin → echo.say → Cedar → sign → dispatch → echo | **PASS** | 50/50 echoed through a real forked worker |
| 1 (timing) | p99 ≤ 50 ms | **NOT RUN** | Rust ring criterion; python-pipe p50 3.9 ms / p99 5.2 ms is not that number |
| 2 | result → SQLite, monotonic `causal_seq` | **PASS** | 200/200 rows, strictly monotonic, gaps permitted |
| 3 | worker kill → restart < 200 ms, DAG FAILED | **PASS** | restart 18.8 ms, downstream `BLOCKED_BY_a`, 0 zombies |
| 4 | `remote-content` + `file.write` → denied | **PASS** | denial recorded, no effect, control write allowed |
| 5 | stale nonce → `DENIAL_PROOF_STALE_NONCE` | **PASS** | in-process replay **and** replay after restart |
| 6 | `pre_state_hash` mismatch → deny, no effect | **PASS** | denial recorded, file absent |
| 7 | 100 SIGKILLs, no fd/zombie leak | **PASS** | fd 17→17, 0 zombies at every checkpoint |
| 8 | workers spawn inside Landlock | **NOT RUN** | no sandbox in the reference impl |
| 9 | heartbeat timeout kills and reaps | **PASS** | detected at 801 ms (timeout 800), `/proc` entry gone, 0 zombies |
| 10 | canonical parity Rust vs Python | **NOT RUN** | needs a Rust dump; 405-variant matrix built, 405 unique digests |
| 15 | crypto-shred schema shape | **PASS** | (a)–(d) all asserted by `PRAGMA` + a real `PURGED` insert |

Stability: 3 consecutive full runs produced identical verdicts; crash test 2/2.

### Split-model reconcile test (the actual PASS criterion)

`crashtest.py`, three probes, all PASS:

| Probe | What it does | Result |
|---|---|---|
| A | corrupt 5 projection rows, leave audit intact → reconcile | repaired 5, parity restored, row count preserved |
| B | `DELETE FROM beliefs` → rebuild from `belief_audit` | 60 rows rebuilt, **byte-identical** (`294d57fdcea81785` before and after) |
| C | insert an audit row with no `commit_log` marker | **refused**, not repaired: `audit rows exist in transactions with no commit marker` |

C is the one worth keeping. A reconcile that "fixed" a torn commit by trusting the audit row
would bless a half-write; refusing is the correct behaviour and it is tested.

---

## §2 Divergences found, and what they were

Every FAIL during development, with the classification. Four were **reference-impl bugs**; one
was a **blueprint-adjacent** discovery.

| # | Symptom | Section | Class | Root cause |
|---|---|---|---|---|
| 1 | `UNIQUE constraint failed: commit_log.tx` | §2.4 | **impl bug** | `_next_tx()` read `MAX(tx)` from `belief_audit`, but event-only commits also consume tx numbers. Derive from `commit_log`, the one table both paths write. |
| 2 | gate 2: `SQLite objects created in a thread can only be used in that same thread` | §2.4 | **impl bug** | the single-writer connection crossed threads. `check_same_thread=False` is safe precisely because this class is the only writer. |
| 3 | gates 4/6: everything denied with *no permit* | §4.3 | **blueprint ambiguity** | §4.3 has **no permit for `file.*`** at all. The forbid is correct, but with no permit the effectuation path is unusable, so the gates could only ever test denial. Added a `permit-file-home` scoped to `/home/` and `user-typed`/`local-file`. **Worth a §4.3 look in v2.0** — see §4. |
| 4 | gate 5: replay after restart **accepted** | §2.7 | **impl bug** | nonce store was purely in-memory, so a restart forgets every used nonce and replay defence fails open. Fixed by rehydrating from `events.intent_hash` at boot. **This is a real design requirement the blueprint states only implicitly** ("session-scoped"). |
| 5 | gate 4: `DENY_POLICY_REMOTE_CONTENT_WRITE` never matched | §4.2 | **impl bug** | emitted `DENY_` prefix; the blueprint's code is `DENIAL_POLICY_REMOTE_CONTENT_WRITE`. Every `DENIAL_*` code in v1.4.1 uses the `DENIAL_` prefix and there is no `DENY_*` anywhere — the typo was mine, caught only because the gate compared against the literal string. |

Item 3 is the only one that is not straightforwardly my fault, and it is worth stating
precisely: §4.3's bundle contains fordbids and internal-scheme permits but no `file.*` permit,
so "the policy bundle permits file writes from user-typed intents" is **not** in the blueprint.
The reference impl had to add one to test the forbid. Whether §4.3 should contain it is a
blueprint question, not a reference-impl question — logged, not fixed in v1.4.1.

---

## §3 What each NOT RUN needs

| Gate | Stub in the reference impl | Real implementation |
|---|---|---|
| 1 (timing) | `ring_stub.py` — `os.pipe` + length-prefixed frames | `crates/ultron-ipc` SPSC shared-memory ring, `tests/phase1/gate_01.sh` (TASKS/007) |
| 8 | none — plain `subprocess.Popen` | `crates/ultron-supervisor/src/sandbox/landlock.rs`, `tests/phase1/gate_08.sh` (TASKS/010). Needs kernel 6.7+; **this host is ABI 2** |
| 10 | `intent.py` canonical form (length-prefixed, presence-preserving) | `prost` + Python `protobuf` over `proto/ultron/v1/tool_call.proto`, `tests/phase1/canonical_parity` (TASKS/006b). Needs cargo |

Two stubs are labelled in-source and are `STUB — interface only` in their module docstrings:
`ed25519_stub.py` (HMAC, explicitly **not crypto**) and `ring_stub.py` (pipe, explicitly **not
shared memory**). No gate asserts a property that either stub is responsible for.

---

## §4 Differential-oracle assessment

If Rust `TASKS/001–015` diverges from this reference, where is it caught?

### Caught (the reference is a usable oracle)

| Divergence | Caught by | Why |
|---|---|---|
| Wrong denial code for remote-content write | gate 4 | compares the **literal** `DENIAL_POLICY_REMOTE_CONTENT_WRITE`; caught my own `DENY_` typo |
| Nonce replay accepted after restart | gate 5 | runs two processes, so an in-memory-only store fails |
| `causal_seq` not monotonic, or assigned by the caller | gate 2 | 200 rows through the queue, asserts `b > a` |
| Restart slower than 200 ms, or a zombie left behind | gate 3, gate 7 | wall-clock + `/proc` zombie scan; 100 iterations catch leaks |
| Heartbeat timeout that signals but never reaps | gate 9 | asserts `/proc/<pid>` is **gone**, not that `kill` returned 0 |
| `SUPERSEDE` implemented as UPDATE-in-place (no second row) | gate 2 row count + `uq_beliefs_one_active` | two ACTIVE rows are rejected by the schema |
| `PURGED` not admitted by the CHECK, or ciphertext nullable | gate 15 | PRAGMA introspection + a real `INSERT` |
| Canonical form collapsing absent/empty | gate 10 self-check | asserts absent ≠ empty at the byte level |

### Missed (the reference cannot see it)

| Divergence | Why it slips through | Mitigation in the Rust suite |
|---|---|---|
| **Any sandbox escape or Landlock misconfiguration** | gate 8 is NOT RUN here | TASKS/010's `gate_08.sh` on a 6.7+ host — no substitute exists |
| **`connect(2)` supervisor semantics** (FLAG_CONTINUE, ADDFD) | reference has no seccomp; `net.fetch` is unimplemented | S0 probe (`docs/spikes/S0.md`, PASS in C) + TASKS/010b |
| **Actual signature/verification properties** | HMAC stub verifies with the signer's own secret | TASKS/006's known-answer Ed25519 test |
| **Protobuf wire compatibility** | reference canonical form is not protobuf | TASKS/006b, needs the Rust dump this reference can generate |
| **Ring performance and SPSC correctness** | pipe, single producer, blocking I/O | TASKS/001 + S1 spike |
| **Memory-replay latency at scale** | reference folds Python dicts | P1@100k is the closest measure, and it **fails** the 50 ms target |
| **Concurrency beyond one writer** | reference is single-threaded by construction | §2.4 says one writer, so this is out of scope rather than untested |

**Specificity verdict: HIGH for Phase 1 control flow, NIL for the security boundary.**
The reference pins down error codes, ordering, restart accounting, nonce lifetime, DAG failure
propagation and the split-model commit discipline — all things a Rust rewrite can silently get
wrong. It says nothing about sandboxing, signatures or seccomp, which is why gates 8, 10 and
the seccomp work must be built and tested against real components on a real host.

The strongest single artifact for the Rust suite is gate 4: it compares the literal error
string, and it already caught a one-word divergence in a 300-line PolicyResult constructor.

---

## §5 Structural notes for v2.0

**The commit_log is what makes reconcile honest.** The write model writes audit + projection +
a commit marker in one transaction. `reconcile()` distinguishes *unprojected* (repairable) from
*torn* (refuse). Without the marker, "audit says X, projection says Y" is unresolvable — you
cannot tell a crash from corruption.

**`belief_audit` carries the full row, not a patch.** Each audit row is self-contained, so a
fold never has to walk backwards. The cost is duplication (1.45 rows per event); the benefit is
that a replay is a single forward pass.

**P8 did not exist.** The brief said to reuse P8's Cedar results; `ls docs/prototypes/` shows
no P8. `cedar_stub.py` is a fresh forbid-first evaluator. It is not named accurately — the file
holds real evaluation logic, only the *parser* is absent. Renaming it would break the brief's
file list, so the mismatch is recorded here instead.

**Known limitations, stated rather than hidden.** `Supervisor.restart_after_failure` only
implements `one_for_one` in practice; `rest_for_one` is a constructor parameter with no
distinct behaviour. The DAG planner handles chains only. `flush()` in `memory_worker.py` polls
with a deadline rather than waiting on `task_done()`. None of these are exercised by a gate, and
none are claimed.
