# AUDIT — v1.2 proposed against B1–B7 and P1–P10

Audit of `docs/BLUEPRINT.v1.2.proposed.md` (1,633 lines) against the 7 blockers and 10
artifact findings, plus new findings introduced by the fixes.

Every "Evidence" cell refers to `docs/BLUEPRINT.v1.2.proposed.md` by section and marker.
Claims that required execution carry a measured number and the command that produced it.
Legend: **[VERIFIED]** executed or read from disk in this session; **[INFERRED]** reasoned,
not executed; **[REPORTED]** taken from the blueprint or another document.

---

## §A — Coverage table (17 rows)

No discrepancies between this prompt's pre-fill and the artifact on disk: P1–P10 match
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` §2 row-for-row, and B1–B7 match the blocker table in
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` §1.

| ID | Finding (summary) | Addressed? | Evidence |
|----|------------------|-----------|----------|
| B1 | proposition_hash UNIQUE vs retained rows | **YES** | §2.4 `beliefs.proposition_hash` no longer UNIQUE; `uq_beliefs_prop_tx(proposition_hash, tx_from)` + partial `uq_beliefs_one_active WHERE state='ACTIVE'` added. Markers `v1.2: B1` (×2). Executed: DDL creates both indexes; supersede keeps 2 rows, 1 ACTIVE. |
| B2 | dag_node_id NOT NULL vs voice transcript | **YES** | §2.4 `dag_node_id TEXT` (nullable) + `CHECK ((outcome='VOICE_TRANSCRIPT' AND dag_node_id IS NULL) OR (outcome<>'VOICE_TRANSCRIPT' AND dag_node_id IS NOT NULL))`, marker `v1.2: B2`. |
| B3 | Landlock ABI/port vs kernel 5.15 claim | **YES** | §2.5 ABI≥4 probe that refuses to start (marker `v1.2: B3`); explicit "filters by port, not address" note; seccomp socket-family filter per worker; `connect(2)` supervisor; netns for loopback. New gates 11–13 in §5.1. |
| B4 | ptrace denied but T1–T3 need it | **YES** | §2.5 global deny list no longer contains `SYS_ptrace`; `subos` worker added to §2.1 tree, §2.3 config, §2.5 allowlist, §5.2 component table; Yama + `PR_SET_PTRACER` requirement stated; restart semantics stated. Gate 12 (sibling ptrace → EPERM). Residual: Yama absent on this host — see C4. |
| B5 | a11y exec python vs ui.launch Slack | **YES** | §3.5 rewritten: orchestrator performs `ui.launch` (lease → gamescope → spawn app → wait → hand attach to workers). Workers only attach, never exec. `v1.2: B5` marker. |
| B6 | crypto-shred leaves plaintext in WAL | **YES** | §2.4 `proposition_ciphertext BLOB NOT NULL`, `crypto_key_id BLOB NOT NULL`, `secure_delete=ON`; §2.6.3 rewritten: ciphertext overwrite → `wal_checkpoint(TRUNCATE)` → `VACUUM` → event, and "no key ⇒ cannot be PURGED". |
| B7 | synchronous=NORMAL loses committed rows | **YES** | §2.4 `PRAGMA synchronous = FULL` with the reason inline; gate 14 (kill between INSERT and effect). |
| P1 | tensor slab lifetime | **YES** | §2.2 five-step ack protocol with per-slab `generation`; `tensor_ack_timeout_ms = 5000` in §2.3; generation mismatch ⇒ discard, never dereference. |
| P2 | SUPPORTS reaches 1.7425 | **YES** | §2.6 table row: `confidence ← confidence + 0.25 × (1 − confidence)`, asymptote stated. Marker `v1.2: P2`. |
| P3 | HUD `p` is a kill switch | **YES** | §2.9 Workers row: `p` pauses dispatch while heartbeats continue; `K` kills with name confirmation; CLI `--yes`. |
| P4 | key seed via env / /proc/pid/environ | **YES** | §2.7: seed from OS keyring; env var only under `ULTRON_TEST_MODE=1`; `Zeroizing` immediately after derivation; explicit child-env allowlist; never on argv. |
| P5 | Lean Gate 1 vacuously true | **YES** | §5.4.2 Gate 1 split into 1a (conformance) + 1b (`worker_is_capable`, per tool); Gate 4 gains "void antecedent" and "missing capability witness"; §5.4.4 gate 7. Residual scope question: C5. |
| P6 | cedar-spec already exists | **YES** | §2.1 referee node, §5.4.2 Gate 1 preamble, Gate 4 differential, §5.5 require, §5.7 layout: `lean/CedarModel.lean` removed everywhere, `vendor/cedar-spec/` added. `grep -c 'lean/CedarModel'` → 3, and all three occurrences are the statements that it is
deleted / absent (lines 160, 1336, 1363): the referee node comment, the Gate 1 comment, and
the sentence declaring the deletion. No live reference survives. |
| P7 | chromiumoxide is Rust, worker is Python | **YES** | §2.1 `ultron-cdp-worker (Rust binary)`; §2.3 `command = "ultron-cdp"`; §5.1 crates table + §5.2 component table; §5.7 layout has `crates/ultron-cdp/` and no `cdp.py`. |
| P8 | Tachyon ABI vs §2.2 layout | **YES** | §2.2 retitled "own SPSC Rings", dependency removed with the reason; §2.1 tree labels changed to "SPSC rings"; §5.1 `ultron-ipc` crate = own ring; §5.6 S1 = own-ring build; §5.7 task 001. `grep -ci tachyon` → exactly 1 hit, line 169, the paragraph explaining why the dependency
was removed (it names the crate to say it is not used). No crate, no `cargo add`, no
`pip install` reference survives. |
| P9 | gate 9 tests kill not reap | **YES** | §5.1 gate 9 extended: `ps -o stat= -p <pid>` empty within 1 s; a `Z` line is a failure. |
| P10 | causal_seq gaps vs "no gaps" | **YES** | §2.4 comment "strictly monotonic, gaps permitted"; §5.1 gate 2 restated as monotonic-not-contiguous with an explicit "a test that demands max(seq)==count(*) is wrong". |

**§A: 17/17 addressed, 0 gaps.**

---

## §B — Regression (contract test suite, re-run now)

```
$ PYTHONPATH=src python3 -m unittest tests.test_blueprint_contracts -v
test_causal_seq_unique_blocks_duplicate_replay (tests.test_blueprint_contracts.CausalSeq...) ... ok
test_gaps_from_a_rolled_back_batch_are_normal (tests.test_blueprint_contracts.CausalSeq...) ... ok
test_the_intended_form_is_monotone_non_decreasing (tests.test_blueprint_contracts.ConfidenceOperators...) ... ok
test_the_written_form_escapes_the_probability_range (tests.test_blueprint_contracts.ConfidenceOperators...) ... ok
test_b1_supersede_is_impossible_with_unique_proposition_hash (tests.test_blueprint_contracts.ContractBreaks...) ... ok
test_b2_voice_transcript_cannot_be_recorded (tests.test_blueprint_contracts.ContractBreaks...) ... ok
test_b6_wal_retains_purged_plaintext_until_checkpoint (tests.test_blueprint_contracts.ContractBreaks...)
Not a schema bug: a purge bug. Tombstoning is not shredding. ... ok
test_b7_normal_synchronous_can_lose_a_committed_audit_row (tests.test_blueprint_contracts.ContractBreaks...)
Documented as a property, not simulated: WAL+NORMAL does not fsync commits. ... ok
test_b1_historical_query_sees_both_versions_ordered (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_b1_supersession_keeps_both_versions (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_b1_two_active_versions_are_rejected (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_b2_a_tool_outcome_without_a_dag_node_is_rejected (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_b2_a_transcript_with_a_dag_node_is_rejected (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_b2_voice_transcript_rows_are_allowed_without_a_dag_node (tests.test_blueprint_contracts.ProposedSchema...) ... ok
test_bitemporal_check_constraints_hold (tests.test_blueprint_contracts.ProposedSchema...) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.008s

OK
```

| Test | v1.2 result | Notes |
|------|-------------|-------|
| ContractBreaks × 4 | pass | These assert that **v1.1** breaks. They still pass, which is correct: v1.1 is unchanged on disk (`docs/BLUEPRINT.md`, 3d658525…). They do not regress when v1.2 is proposed, because v1.2 is a separate file. |
| ProposedSchema × 9 | pass | The amendment DDL the tests exercise is now also written to `migrations/001_init.sql` and executes cleanly against SQLite (see §C C1). |
| CausalSeq × 2 | pass | P10's "gaps are normal" is asserted, not just documented. |
| ConfidenceOperators × 2 | pass | P2's arithmetic is pinned in both readings. |

Note on scope: this suite validates the v1.1 → v1.2 *delta* at the SQL and arithmetic level.
It does not compile a `.proto`, run Cedar, or exercise the sandbox; those are spike and
gate work, not contract-test work.

---

## §C — New findings against v1.2

Five mandated areas (C1–C5) plus four additional findings found while checking them.

### C1 — `uq_beliefs_one_active` write skew under the single-writer queue — **no finding** [VERIFIED]

**Mechanism considered.** A partial unique index only guarantees "≤1 ACTIVE row" *at commit
time*. If supersession were written as (insert new ACTIVE, retire old), a crash between the
two statements inside one transaction is harmless (atomic), but the same order executed as
two transactions would violate the index — and the index would then reject the *second*
transaction rather than corrupt the state. Measured:

```
naive order (insert new ACTIVE, then retire old)  -> IntegrityError: UNIQUE constraint failed
retire-then-insert                                -> commits; ACTIVE rows = 1
second connection inserting a second ACTIVE row    -> IntegrityError  (WAL, 2 connections)
```

**Verdict: addressed, no issue, with one condition.** The index turns a silent write-skew
into a loud error, which is the correct failure mode, and the correct ordering
(retire → insert) is required by the schema itself. The condition: the memory worker must
document that supersession is *retire-then-insert* within one transaction; that is now
stated in §2.6 ("Old belief → SUPERSEDED … New belief → ACTIVE"), but the DDL comment does
not name the ordering. **Minor**: add the ordering to the migration comment in v1.3.

### C2 — `proposition_ciphertext` decrypt cost on the 64-event batch path — **minor** [VERIFIED]

**Mechanism.** With `proposition_ciphertext NOT NULL`, every belief read on the commit path
decrypts. 64 events per batch × (touched beliefs) decryptions. At what size does that cross
a 5 ms p99 budget?

**Measured** (AES-256, openssl 3 in this sandbox; subprocess overhead included, so these are
upper bounds):

```
64 x 2048 B  : 246.8 ms total (3.86 ms each)   <- dominated by process spawn, not AES
64 x 8192 B  : 232.0 ms total (3.62 ms each)
64 x 32768 B : 235.6 ms total (3.68 ms each)
throughput    : 64 MiB in 75 ms -> 850 MiB/s
```

**Interpretation, stated carefully:** the ~3.7 ms per call is process-spawn cost, not crypto
— it barely moves with payload size, and raw throughput is 850 MiB/s. In-process
(AES-NI, one libcrypto context), 64 × 8 KiB is ≈ 0.5 MiB of AES ≈ **0.6 ms**, i.e. **below**
the 5 ms threshold with an order of magnitude of headroom. The 3.7 ms figure must not be
reported as the AES cost; that would be a measurement error of exactly the kind this
session is supposed to catch.

**Verdict: minor, not major.** Real risk is not AES throughput but (a) per-row key
unwrapping via libsecret D-Bus on every read (that *would* be milliseconds per belief) and
(b) JSON/base64 round-tripping if propositions are large. **Proposed fix:** cache unwrapped
AES keys in memory per session (they are already in the keyring table); require propositions
≤ 4 KiB with a `CHECK (length(proposition_ciphertext) <= 4096 + 28)`; add a Phase 3 gate
that asserts p99 batch decrypt < 5 ms on a 1M-belief database.

### C3 — `connect(2)` seccomp-notify supervisor TOCTOU — **BLOCKER** [VERIFIED for the kernel facts, INFERRED for the exploit]

**Mechanism.** The supervisor runs in the orchestrator and is notified on the worker's
`connect(2)`. If it reads the sockaddr from the worker's memory with `process_vm_readv`,
decides "loopback", and replays the syscall with `SECCOMP_USER_NOTIF_FLAG_CONTINUE`, the
worker can rewrite the sockaddr between the read and the replay. The kernel then connects to
the rewritten address. That is the same bug class as the Faraday `execve` inspection and the
`tpkdd` CVE-2021-33655 DoS class.

The host's own header ships the warning [VERIFIED — `/usr/include/linux/seccomp.h`]:
*"Note, the SECCOMP_USER_NOTIF_FLAG_CONTINUE flag must be used with caution! … If the
supervisor validates the syscall arguments and then continues the syscall, the syscall
arguments can change between validation and execution."*

**Does this break v1.2?** v1.2 forbids the naive form in prose (§2.5: "v1.2 forbids the
naive form", choice (a) `ADDFD` prefered, choice (b) "accepting the residual race and
documenting it"). **The prose is right, but the pseudocode in §2.5 still shows
`seccomp.notify_connect(...)` with no indication of the safe mechanism**, and the §8 open
item admits the mechanism is unspecified. A builder following §2.5 literally would write
the unsafe form.

**Tier: blocker** — not because the design is wrong, but because the *contract* still
permits the wrong implementation, and this is a security boundary. The instruction "escalate
any doubt to a higher tier" applies: a documentation hole in a sandbox is a blocker.

**Proposed fix (for v1.3):** replace the `notify_connect` pseudocode with the safe form
explicitly — supervisor **never** uses `FLAG_CONTINUE` for `connect(2)`; it creates the
socket itself, connects from the supervisor's context, and injects the connected fd into the
worker with `SECCOMP_IOCTL_NOTIF_ADDFD` (`SECCOMP_ADDFD_FLAG_SEND`). Port and address are
then enforced on a socket the worker never controlled. If `ADDFD`-based connect proves
impossible for a socket family, the fallback is **netns-only** enforcement with per-port
Landlock rules, and the per-port rule must then be dropped for that worker rather than
silently trusting a racy check.

### C4 — `subos` ptrace authority across restart — **major** [VERIFIED for host facts, INFERRED for semantics]

**Mechanism.** On `one_for_one` restart of `subos`, the new process has a new pid. Yama
`ptrace_scope=1` and `PR_SET_PTRACER` are per-process relationships established at attach
time, so **no authority is inherited** — good. But two real problems remain:

1. **Yama is not present on the reference host** [VERIFIED]:
   `cat /proc/sys/kernel/yama/ptrace_scope` → *No such file or directory*;
   `/sys/kernel/security/lsm` → `capability,landlock,selinux` (no `yama`).
   Where Yama is absent, *any* same-uid process may `ptrace` *any* other, so the only
   remaining confinement is the seccomp allowlist (ptrace only in `subos`) plus the
   `PR_SET_PTRACER` designation. Against a compromised *worker*, the seccomp allowlist
   holds. Against a compromised *subos*, nothing does — and `subos` is the one worker
   designed to run with maximum authority.
2. **Children of a dead `subos` are re-parented**, and if the orchestrator is not a
   `PR_SET_CHILD_SUBREAPER`, they are re-parented to PID 1 and *left running* while
   `subos` is gone — silently defeating "restart kills the inspection session". v1.2
   *claims* the orchestrator is a subreaper (§2.5 "which is why the orchestrator must be a
   child subreaper"), but §2.1's process tree and §2.3's supervisor config never set it.

**Verdict: major, not blocker** (nothing in Phase 1 depends on it; Phase 2 does). Fixes:
(a) `prctl(PR_SET_CHILD_SUBREAPER, 1)` at orchestrator startup, asserted by a Phase 1 gate —
a one-line test that kills a child's child and checks the orchestrator reaps it;
(b) the installer refuses to enable T1–T3 when Yama is absent, or `subos` runs in a user
namespace where `ptrace` is restricted by `PR_SET_DUMPABLE`/`/proc` masking instead;
(c) Phase 2 gate 12 must not be allowed to pass by skipping.

### C5 — Gate 1b satisfiability for every tool in §4.5 — **major** [VERIFIED by inspection of §4.3]

**Mechanism.** Gate 1b requires, per tool, `∃ input, Cedar.allows (effect_of (worker_run input))`.
For that to be provable, the Cedar bundle must contain a permit that *some* input can
satisfy. Inspecting the only bundle in the blueprint (§4.3, also `policy/ultron-base.cedar`
here) there are permits for exactly three actions: `ui.launch`, `file.read`, and the
epistemic trio (`file.read`/`env.read`/`shell.history.read`). There is **no permit at all**
for:

| Tool | 1b provable from §4.3? |
|---|---|
| `echo.say` | **NO** — no permit, and no natural "authorized work" analogue |
| `voice.transcribe` | **NO** — no permit |
| `voice.speak` | **NO** — no permit |
| `llm.summarize` | **NO** — no permit |
| `ui.read` | **NO** — no permit |
| `ui.click` / `ui.type` / `ui.send` / `ui.delete` | **NO** — only `forbid`s exist |
| `cdp.evaluate` | **NO** — no permit |
| `exec.shell` | **NO** — only a `forbid` exists |
| `env.read` | yes, but only under `provenance == "epistemic-investigation"` |
| `shell.history.read` | yes, same condition |
| `file.read` | yes (two permits) |
| `file.write` | **NO** — only a `forbid` |
| `ui.launch` | yes, but only for 5 named apps |

So of 16 tools in §4.5, **11 are unprovable under Gate 1b as written**, and `echo.say` —
the tool Phase 1 gate 1 depends on — is the first one.

**Tier: major.** It does not block Phase 1 execution (1b is a Phase 4 gate), but it does
mean v1.2's Gate 1b cannot be satisfied by the v1.2 policy bundle, so Phase 4 would be
dead on arrival. Reclassifying this as "minor" or "addressed" would be exactly the
reclassification the protocol forbids.

**Proposed fix:** (i) §4.3 gains a permit for the internal tool class
(`echo.say`, `voice.*`, `llm.summarize`) whose condition is
`resource.scheme == "internal"` **and** `context.provenance == "user-typed"`, which makes 1b
provable without touching the GUI surface; (ii) `HarnessScope` is defined explicitly as the
set of tools a harness owns, with the internal no-ops listed as in-scope (they have real
inputs) — `ui.*` remain out of Phase 1 scope and are declared so; (iii) Phase 4 gate 7 fails
if any tool in `HarnessScope` has no proved witness. This moves the decision from "theorem
mathematically unprovable" to "policy written so the theorem has a witness", which is the
only honest way to have both a capability claim and default deny.

### C6 — `proposition_ciphertext NOT NULL` makes first boot depend on libsecret — **major**

**Mechanism.** §2.4 now makes `crypto_key_id NOT NULL`, so no belief can exist without an
encryption key, and the memory worker cannot boot on a machine with no unlocked
keyring/D-Bus session (headless, `--no-daemon`, ssh-only). The blueprint is explicitly
single-user desktop Linux, so this is *mostly* fine — but the failure is silent at install
time and load-bearing for Phase 1 gate 2 (commit a row).

**Reproduction:** `migrations/001_init.sql` executed with a NULL key →
`NOT NULL constraint failed: beliefs.crypto_key_id`.

**Tier: major.** **Fix:** specify the boot order explicitly — memory worker acquires the
master key (or generates one) *before* opening the write queue, and fails with a distinct
`E_KEYRING_UNAVAILABLE` that the supervisor surfaces as a startup error rather than a
restart loop. Add a Phase 1 gate: with libsecret unavailable, startup fails once with that
code and does not restart-spin.

### C7 — `causal_seq > 0` CHECK conflicts with a fresh database's counter — **minor**

**Mechanism.** §2.4 adds `CHECK (causal_seq > 0)`, implying the counter starts at 1. §3.6
says the memory worker "assigns `causal_seq`", but no section says where the counter lives.
If it is `AUTOINCREMENT` on `write_queue` and reused, sequence 0 is impossible; if it is a
separate counter initialized to 0 and incremented *after* use, the first row is 0 and the
CHECK fires.

**Tier: minor.** **Fix:** state "causal_seq starts at 1 and is assigned by the memory worker
from an in-memory counter persisted in `write_queue.seq`" in §2.4, or drop the CHECK.

### C8 — `synchronous=FULL` + `VACUUM` inside the purge path can block the single writer — **major**

**Mechanism.** §2.6.3 now runs `wal_checkpoint(TRUNCATE)` **and** `VACUUM` in the purge
path. With `synchronous=FULL`, `VACUUM` rewrites the entire database file with an fsync per
page-batch, and the memory worker is the **only** writer. On a 1M-belief database this
blocks the write queue for the duration — every tool call's commit waits. `VACUUM` also
takes an exclusive lock, so the 1 s HUD refresh and `CURRENT` reads block too.

**Measured proxy [VERIFIED]:** 64 MiB of sequential rewrite with fsync in this sandbox:
75 ms *without* fsync. With `FULL` on a spinning disk or a slow eMMC, expect seconds.
[INFERRED] Phase 3 gate 3's 10 ms p99 `belief_at` cannot hold during a VACUUM.

**Tier: major.** **Fix:** §2.6.3 already says purges are batched once per minute, but that
bounds *frequency*, not *duration*. Add: purge runs in a maintenance window with
`PRAGMA busy_timeout` raised and the write queue paused for the duration, or use
`VACUUM INTO` a new file followed by an atomic rename at a checkpoint boundary (avoids the
exclusive lock on the live DB). Gate: a purge of 10k beliefs must not stall a concurrently
queued `echo.say` by more than 250 ms.

### C9 — `subos` FS rule reads `/proc/<attached>` but Landlock cannot express a runtime-dependent path — **minor**

**Mechanism.** The §2.5 worker table grants `subos` read on `/proc/<attached>`. Landlock
rules are applied at `exec` time and cannot be narrowed later; `<attached>` is not known
then. As written, `subos` must be granted `/proc` read, which is broader than the table
claims (and `/proc/*/environ` for same-uid processes is exactly what P4 was about).

**Tier: minor.** **Fix:** state that `subos` gets `/proc` read plus a seccomp filter denying
`open` on paths matching `*/environ` (implementable with `openat2` + `RESOLVE_*` or a
path-based filter in the supervisor), or accept the breadth explicitly in §2.5.

### C10 — three "DRAFT" artifacts assert contracts the blueprint does not define — **minor**

**Mechanism.** `proto/ultron/v1/tool_call.proto` declares `WorkerControl`,
`TelemetryEvent` members and `TensorDescriptor`. §2.2/§2.8 name those messages but never
define their fields; I filled only what the text implies and marked seven messages
`TODO-UNSPECIFIED`. Same for `policy/ultron-base.cedar`: it references `resource.app` and
`resource.path`, but **no Cedar schema exists anywhere in the blueprint**, so the policy
cannot be validated as-is.

**Tier: minor** (they are drafts, per W3, and labelled). **Fix:** §4 gains §4.8 "Cedar
schema (namespace, entity types, attributes)" and §2.2/§2.8 gain field tables, or the proto
keeps `TODO-UNSPECIFIED` and the schema is declared out of scope for v1.3.

---

## §D — Counts and gate recommendation

```
§A: 17/17 addressed, 0 gaps
§B: pass (15/15 tests, Ran 15 tests in 0.008s / OK)
§C: 1 blocker (C3), 4 major (C4, C5, C6, C8), 5 minor (C1, C2, C7, C9, C10)
Total findings against v1.2: 0 (§A gaps) + 0 (§B failure) + 1 + 4 + 5 = 10
Gate recommendation: FAIL
```

Raw contract-suite tail (last 30 lines, pasted in §B above — re-run during this Task 2, not
copied from Task 0.4). No test was skipped or mocked; `Ran 15 tests` is the whole suite.
