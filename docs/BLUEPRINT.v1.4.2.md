---
title: ULTRON Engineering Blueprint
version: 1.4.1
status: FINAL (patch: BL-1..BL-4 closed; no v1.5)
scope: single-user, single-host, proof-gated agentic operating layer
platform: Linux only (Windows/macOS = post-v1.0)
---

# ULTRON Engineering Blueprint v1.4.1

<!-- v1.2: B1 B2 B3 B4 B5 B6 B7 P1 P2 P3 P4 P5 P6 P7 P8 P9 P10 -->
**Status: PROPOSED amendment. This file is not the frozen contract until the human appends a §7 row and renames it to `docs/BLUEPRINT.md`. It is self-contained: every section is reproduced, and every edit carries a `<!-- v1.2: Bn -->` or `<!-- v1.2: Pn -->` marker naming the finding it fixes.**

**Status (inherited): Frozen architecture. This document is the build contract. No alternatives, no open research questions. Where a component does not yet exist, the contract specifies its interface and its phase gate.**

---

## §0 How to Use This Document (Agent Instructions)

This document is **reference material**, not a work order.

| Section | For the agent |
|---|---|
| §0, §1 | Read once per session for grounding. Never a task. |
| §2 | Read once per session. Never a task. |
| §3 | Read once per session. Never a task. |
| **§4** | **Build spec.** Literal files and algorithms you write. |
| **§5 gate criteria** | **The definition of done.** Tests that must pass. |
| §5 build order | Human calendar. You only ever see one task from `TASKS/`. |
| §6 | Pre-flight spikes. Reference only. |
| §7 | Changelog. Human-edited. |

**Rules for every session:**

1. Read this file once. Read your assigned task in `TASKS/`. Implement only that task.
2. Only touch files listed in the task's **Files** section.
3. Only add dependencies listed in the task's **Dependencies** section.
4. Run the task's acceptance command before declaring done.
5. If the task is ambiguous, **stop and ask**. Do not invent interface changes.
6. Never modify this file. Amendments are §7 entries made by the human.
7. Never modify `proto/`, `policy/`, or `migrations/` unless the task authorizes it.
8. Never implement anything from a later task or a later phase.

---

## §1 System Vision & Capability Boundaries

### §1.1 What ULTRON Is

A **single-user, single-host, proof-gated agentic operating layer** that:

- Accepts natural-language commands via local voice or text.
- Decomposes commands into a typed acyclic **DAG of Intents**.
- Authorizes every Intent through **in-process Cedar policy evaluation** and **Ed25519 proof verification** before effectuation.
- Executes via a **tiered effectuation stack** (sub-OS first, GUI as fallback).
- Commits every authorized and denied Intent to a **bitemporal, causally-linked SQLite memory** with monotonic causal sequence.
- Runs an **Epistemic Memory Engine** that computes surprise and BALD and spawns **policy-gated background investigations**.
- Evolves its own execution harness through a **four-gate Lean 4 proof pipeline**, with a physically immutable frozen anchor and a capability-floor probe.

### §1.2 What ULTRON Is Not

- **Not AGI.** Governed effectuation only. No unrestricted mode.
- **Not a cloud service.** All compute, memory, verification local. Network calls only on authorized Intent, logged as causal events.
- **Not a model trainer.** Evolution modifies harness only. No gradient descent in loop.
- **Not a security boundary against a compromised kernel or OS.**
- **Not multi-user.** One user, one session, one memory graph.
- **Not distributed.** Single machine. No clustering, no cross-host leases.
- **Not a replacement for user judgment.** Default deny.

### §1.3 Capability Boundaries (Hard Limits)

| Capability | Boundary |
|---|---|
| Sub-OS effectuation | Only apps with exposed debug port (T0), known symbol map (T1), or loaded eBPF uprobe (T2). Symbol-less binaries limited to T3/T4. |
| Epistemic investigation | Every background DAG node passes the same Cedar policy as a user command. Denied investigations logged and dropped, never retried. |
| Self-evolution | Bounded by frozen anchor (read-only mount, hash-checked by referee) and Lean 4 proof gate. No proof = no execution. |
| Voice | Local cascade only. No remote speech API. |
| Memory | Single SQLite database, local disk. No replication. Crypto-shredded rows unrecoverable. |

### §1.4 Effectuation Tiers

| Tier | Mechanism | Determinism | Requirements |
|---|---|---|---|
| **T0** | CDP `Runtime.evaluate` | Full (object-level) | Debug port; app launched by ULTRON or opted in |
| **T1** | LLDB / ptrace + symbols | High (typed variables) | Symbol map; ptrace permission; child process |
| **T2** | eBPF uprobe | Medium (function boundary) | Symbol/offset; kernel 5.x; CAP_BPF or bpftime |
| **T3** | Value scanning (`procodile`) | Low (iterative search) | ptrace permission; observable state change |
| **T4** | Accessibility / GUI | Medium (semantic, lossy) | AT-SPI2; Gamescope for isolation |

The orchestrator holds a **capability descriptor** per app. Sub-OS manipulation dispatched only if descriptor tier ≥ requested tier. Otherwise degrade.

### §1.5 Platform Support Matrix (v1.1 — FROZEN)

| OS | v1.0 | Post-v1.0 |
|---|---|---|
| **Linux (Wayland, Gamescope)** | **Primary target.** All features. | — |
| **Linux (X11)** | **Unsupported.** Requires Wayland. | — |
| **Windows 11** | **Out of scope for v1.0.** | UIA InvokePattern + PostMessage to `WS_EX_NOACTIVATE` windows; no Gamescope equivalent (virtual desktop via Windows Sandbox). |
| **macOS** | **Out of scope for v1.0.** | Accessibility API + `sandbox-exec`. |

**Hard commitment:** v1.0 targets **Omarchy Linux / Wayland only**. Paths like `/dev/shm`, `/proc`, Landlock, Gamescope, `zwlr_virtual_pointer_v1` are Linux-specific. Windows UIA references in §1.4 are forward-pointing, not v1.0 requirements. If a task requires Windows, it is not a v1.0 task.

---

## §2 Component Architecture & Process Topology

### §2.1 Process Tree

```
ultron-orchestrator (Rust, PID 1 of session)
│
├── [Tokio task] dag-planner
├── [Tokio task] cedar-evaluator        (in-process, native Rust)
├── [Tokio task] ed25519-verifier       (in-process, native Rust)
├── [Tokio task] nonce-store            (in-process, ring + disk)
├── [Tokio task] lease-manager          (per-resource fencing)
├── [Tokio task] supervisor-root        (Erlang-style, non-blocking)
├── [Tokio task] keypair-manager        (§2.7)
├── [Tokio task] epistemic-engine       (surprise + BALD, DAG spawner)  [Phase 3]
├── [Tokio task] memory-committer       (sole SQLite writer path)
├── [Tokio task] telemetry-emitter      (§2.8)
│
├── [Supervised child] python -m ultron_workers.voice
│   ├── STT: faster-whisper (local)
│   ├── TTS: Kokoro / Piper (local)
│   └── SPSC rings (§2.2): /dev/shm/ultron/voice-{up,down}
│
├── [Supervised child] python -m ultron_workers.a11y                   [Phase 2]
│   ├── AT-SPI2 reader
│   ├── Provenance classifier (§4.7)
│   └── SPSC rings (§2.2): /dev/shm/ultron/a11y-{up,down}
│
<!-- v1.2: P7 -->
├── [Supervised child] ultron-cdp-worker (Rust binary `ultron-cdp`)     [Phase 2]
│   ├── chromiumoxide client (Rust crate; the worker is Rust because neither
│   │   chromiumoxide nor its CDP transport has a maintained Python equivalent)
│   └── SPSC rings (§2.2): /dev/shm/ultron/cdp-{up,down}
│
<!-- v1.2: B4 -->
├── [Supervised child] python -m ultron_workers.subos                  [Phase 2]
│   ├── T1: LLDB (lldb-server + gdb-remote), T2: eBPF uprobe via bpf(2),
│   │   T3: procodile value scanning. The ONLY worker permitted ptrace.
│   ├── May only attach to a process it spawned, or one the user named
│   │   explicitly (designated via PR_SET_PTRACER by that process's parent)
│   └── SPSC rings (§2.2): /dev/shm/ultron/subos-{up,down}
│
├── [Supervised child] python -m ultron_workers.memory
│   ├── SQLite writer (WAL, single thread)
│   └── SPSC rings (§2.2): /dev/shm/ultron/memory-{up,down}
│
├── [Supervised child] gamescope --headless --expose-wayland
│   │                 --socket /tmp/ultron-gs-{id}                    [Phase 2]
│   └── [Supervised child] target-app (WAYLAND_DISPLAY=/tmp/ultron-gs-{id})
│
<!-- v1.2: P6 -->
└── [Supervised child] python -m ultron_workers.referee                [Phase 4]
    ├── Lean 4 toolchain (lake)
    ├── cedar-spec (vendored read-only checkout of github.com/cedar-policy/
    │   cedar-spec, pinned by commit; supplies Cedar.Spec — no local
    │   lean/CedarModel.lean exists in this repository)
    └── Frozen anchor verifier (read-only mount)
```

### §2.2 IPC Topology (own SPSC Rings)

<!-- v1.2: P8 -->
There is **no third-party IPC dependency**. `ultron-ipc` is a first-party crate that
implements the ring below in ~300 lines of `unsafe` Rust plus a ~100-line Python reader.
The reason is not NIH: `tachyon-ipc` (PyPI, import `tachyon`, C++ core) publishes its own
`ABI.md`, so its control segment is not the segment described here. A security boundary
that depends on a memory layout cannot have two specifications of that layout. Owning the
ring also makes the frame codec fuzzable in-tree and keeps the trusted computing base small.

Each worker has two single-producer/single-consumer rings:

| Ring | Direction | Producer | Consumer | Default |
|---|---|---|---|---|
| `{worker}-up` | worker → orchestrator | Python | Rust | 16 MiB |
| `{worker}-down` | orchestrator → worker | Rust | Python | 16 MiB |

**Ring layout** (per `/dev/shm/ultron/{worker}-{up,down}`):

```
[ 4 KiB control segment ]
  head: AtomicU64, tail: AtomicU64, capacity: u64 (pow2),
  producer_pid: u32, consumer_pid: u32, epoch: u64

[ N MiB data segment ]
  frames: [u32 length][u8 type][payload]
  max frame size: 16 MiB - 64
```

**Frame types:**

| ID | Name | Payload |
|---|---|---|
| `0x01` | `CONTROL` | Protobuf `WorkerControl` |
| `0x02` | `TOOL_CALL` | Protobuf `UltronToolCall` |
| `0x03` | `TOOL_RESULT` | Protobuf `UltronToolResult` |
| `0x04` | `HEARTBEAT` | `{timestamp_ns, rss_bytes, uptime_ns}` (§2.3) |
| `0x05` | `LOG` | `{level: u8, target: str, message: str, fields_json: str}` (§2.8) |
| `0x06` | `TENSOR` | `{dlpack_desc, shm_offset, nbytes}` |
| `0x07` | `SHUTDOWN` | empty |
| `0x08` | `TELEMETRY` | Protobuf `TelemetryEvent` (§2.8) |

**Tensor passing (v1.2 lifetime protocol).**

<!-- v1.2: P1 -->
<!-- v1.2: B3 -->
Producer allocates in a shared slab pool (`/dev/shm/ultron/pool`). The `TENSOR` frame
carries a DLPack descriptor, a pool offset, the slab's `generation: u64`, and `nbytes`.
Consumer reads zero-copy. The slab is **owned by the producer until the consumer acks**,
and the ack travels on the *other* ring — so the protocol has to be explicit or it is a
use-after-free:

1. Producer takes slab `S` with generation `g`, writes the `TENSOR` frame on `{w}-down`
   (or `-up`), and enters state `AWAITING_ACK(S, g)`. It may not reuse `S`.
2. Consumer reads the frame, copies or processes zero-copy, then writes a `CONTROL`
   frame `{ack_offset: S, generation: g}` on its own direction.
3. Producer on receipt of a matching `(S, g)` frees `S` and increments its generation.
4. If no ack arrives within `tensor_ack_timeout_ms` (§2.3, default **5000**), the
   producer declares the consumer wedged: it does **not** free the slab, marks the worker
   `UNRESPONSIVE`, and the supervisor kills it. Slabs held by a killed worker are
   reclaimed wholesale when the worker's ring file is unlinked and recreated — never
   piecemeal, because a stale generation is indistinguishable from a fresh one once the
   owning process is gone.
5. A `TENSOR` frame whose `generation` does not match the consumer's last-seen generation
   for that offset is **discarded and logged**; the consumer never dereferences it. This
   is the only defence against a producer bug, and it is cheap.

"Zero-copy" therefore means "no copy while the slab is live", not "no ownership".

**Ring lifecycle (frozen):**

1. Orchestrator creates ring file, writes header, sets pids to placeholders.
2. Orchestrator spawns child, passes `ULTRON_RING_UP` / `ULTRON_RING_DOWN` env vars.
3. Child opens existing files, fills its pid.
4. Child writes `CONTROL` frame with `outcome=READY`.
5. Orchestrator marks worker `UP` on receipt.

If `READY` is not received within `ready_timeout_ms`, the child is killed and the restart policy applies.

### §2.3 Supervisor Configuration (`ultron.toml`)

```toml
[supervisor]
window_seconds = 60
max_restarts = 5
term_grace_ms = 5000
oom_check_interval_ms = 1000
reap_interval_ms = 100
heartbeat_interval_ms = 2000          # worker emits HEARTBEAT every 2s
heartbeat_timeout_ms = 6000           # no heartbeat for 6s = dead
tensor_ack_timeout_ms = 5000          # P1: unacked slab => consumer wedged (§2.2)

<!-- v1.4.2: D9 — declaration order is significant: rest_for_one restarts every child
     declared after the failed child. memory is declared second so it is never restarted
     as a consequence of a11y, cdp, or subos failure. -->
[supervisor.worker.voice]
command = "python -m ultron_workers.voice"
restart_policy = "one_for_one"
oom_threshold_mb = 1024
ready_timeout_ms = 30000

[supervisor.worker.memory]
command = "python -m ultron_workers.memory"
restart_policy = "one_for_one"
oom_threshold_mb = 512
ready_timeout_ms = 15000

[supervisor.worker.a11y]
command = "python -m ultron_workers.a11y"
restart_policy = "rest_for_one"
oom_threshold_mb = 2048
ready_timeout_ms = 60000

<!-- v1.2: P7 -->
[supervisor.worker.cdp]
command = "ultron-cdp"
restart_policy = "rest_for_one"
oom_threshold_mb = 2048
ready_timeout_ms = 30000

<!-- v1.2: B4 -->
[supervisor.worker.subos]
command = "python -m ultron_workers.subos"
restart_policy = "one_for_one"
oom_threshold_mb = 1024
ready_timeout_ms = 20000
# ptrace is granted to this worker and to no other (§2.5). A restart of subos
# does NOT resume authority over previously attached pids (see §2.5, C4 note).
```

**Heartbeat semantics (v1.1).** Each worker writes a `HEARTBEAT` frame every `heartbeat_interval_ms`. The supervisor tracks the wall-clock of the last heartbeat per worker. If `now - last_heartbeat > heartbeat_timeout_ms`, the worker is declared `UNRESPONSIVE` and terminated (`SIGTERM` → grace → `SIGKILL`) per restart policy. A worker that is blocked on a syscall without a heartbeat for 6 s is dead.

**Restart strategies.** `one_for_one` restarts only the failed child. `rest_for_one` restarts the failed child and every child declared after it.

<!-- v1.4.2: D9 --> **Declaration order is significant.** `rest_for_one` restarts every child declared after the failed child. `memory` is declared second, after `voice` only, so it is never restarted as a consequence of `a11y`, `cdp`, or `subos` failure. Declared order: voice, memory, a11y, cdp, subos. The declaration order is therefore part of the contract, not a presentation detail, and §5.2 gate 6 depends on it.

**Zombie prevention.** Every child spawned with `kill_on_drop(true)`. Reaper task calls `waitpid(-1, WNOHANG)` every `reap_interval_ms`.

**OOM guard.** Every `oom_check_interval_ms`, read `/proc/[pid]/status`, check `VmRSS`, kill if exceeds `oom_threshold_mb`.

**Non-blocking semantics.** Restart attempts requeued; supervisor never blocks. A begun handler always completes; kill latency bounded by one handler turn.

### §2.4 SQLite Schema (Frozen, v1.1; amended v1.2)

<!-- v1.2: B1 B2 B6 B7 P10 -->

```sql
<!-- v1.2: B7 -->
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;        -- was NORMAL: a committed ALLOWED/DENIED row is
                                  -- evidence; NORMAL can lose it on power loss AFTER
                                  -- the effect already happened. Cost is one fsync
                                  -- per batch (<=64 events), not per event.
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
PRAGMA secure_delete = ON;        -- B6: tombstoned plaintext must not survive in freed pages

CREATE TABLE events (
  id              INTEGER PRIMARY KEY,
  -- P10: strictly monotonic, gaps permitted. causal_seq is assigned at commit from an
  -- in-memory counter seeded to max(existing)+1 at startup (never 1 on a non-empty db);
  -- a rolled-back batch leaves a gap, which is correct.
  -- <!-- v1.3: C7 -->
  causal_seq      INTEGER NOT NULL UNIQUE,
  -- B2: nullable, because a voice transcript has no DAG node yet (§3.1).
  dag_node_id     TEXT,
  intent_hash     BLOB NOT NULL,
  proof_hash      BLOB NOT NULL,
  effect_pre_hash BLOB,
  effect_post_hash BLOB,
  outcome         TEXT NOT NULL,
  timestamp_ns    INTEGER NOT NULL,
  provenance      TEXT NOT NULL,
  -- <!-- v1.2: B2 --> the two vocabularies are tied together by the database, not by
  -- convention.
  CHECK ( (outcome =  'VOICE_TRANSCRIPT' AND dag_node_id IS NULL)
       OR (outcome <> 'VOICE_TRANSCRIPT' AND dag_node_id IS NOT NULL) ),
  CHECK (causal_seq >= 1),   -- <!-- v1.3: C7 --> counter starts at 1, never 0
  CHECK (outcome IN ('ALLOWED','DENIED_POLICY','DENIED_PROOF','DENIED_EFFECT_MISMATCH',
                     'DENIED_LEASE_STALE','FAILED_WORKER','FAILED_TIMEOUT','VOICE_TRANSCRIPT')),
  CHECK (provenance IN ('USER_TYPED','APP_RENDERED','REMOTE_CONTENT',
                        'SYSTEM_NOTIFICATION','EPISTEMIC_INVESTIGATION'))
);
CREATE INDEX idx_events_dag ON events(dag_node_id);
CREATE INDEX idx_events_seq ON events(causal_seq);

CREATE TABLE beliefs (
  id               INTEGER PRIMARY KEY,
  -- B1: no UNIQUE here. §2.6 keeps BOTH rows on supersession, and both carry the
  -- same proposition_hash; per-version uniqueness is enforced below instead.
  proposition_hash BLOB NOT NULL,
  -- <!-- v1.2: B6 --> ciphertext, never plaintext. Always encrypted at rest; the key lives in
  -- `keyring` wrapped by the OS keyring master. A row with crypto_key_id IS NULL
  -- can never be marked PURGED (see §2.6.3).
  -- <!-- v1.3: C2 --> bounded so a batch decrypt has a known upper cost: 4096 plaintext
  -- bytes + 12-byte nonce + 16-byte tag. Unwrapped AES keys are cached in memory for the
  -- session (never re-fetched per row from libsecret, which is a D-Bus round trip).
  proposition_ciphertext BLOB NOT NULL
    CHECK (length(proposition_ciphertext) <= 4124),
  confidence       REAL NOT NULL,
  precision        REAL NOT NULL,
  decay_rate       REAL NOT NULL DEFAULT 1.0,     -- §2.6: multiplied by γ on supersession
  state            TEXT NOT NULL,
  valid_from       INTEGER NOT NULL,
  valid_to         INTEGER,
  tx_from          INTEGER NOT NULL,
  tx_to            INTEGER,
  efe_current      REAL,
  bald_pending     REAL,
  source_event_id  INTEGER REFERENCES events(id),
  crypto_key_id    BLOB NOT NULL,                  -- B6: always present; §2.6.3
  CHECK (state IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED','PURGED')),
  CHECK (confidence >= 0.0 AND confidence <= 1.0),
  CHECK (decay_rate >= 1.0),
  CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CHECK (tx_to    IS NULL OR tx_to    >= tx_from)
);
CREATE INDEX idx_beliefs_state ON beliefs(state, valid_from, valid_to);
CREATE INDEX idx_beliefs_prop  ON beliefs(proposition_hash);
-- <!-- v1.3: C1 --> SUPERSEDE ordering is part of the contract: within one transaction,
-- retire the old row (state='SUPERSEDED', valid_to=now) BEFORE inserting the new ACTIVE
-- row. The reverse order violates uq_beliefs_one_active and is rejected — measured in
-- docs/AUDIT.v1.2.findings.md §C C1.
-- B1: one row per (proposition, system-time version). Two supersessions at the same
-- tx_from are the same version by definition; the writer serializes, so this never
-- fires in practice and catches a bug if it ever does.
CREATE UNIQUE INDEX uq_beliefs_prop_tx
  ON beliefs(proposition_hash, tx_from);
-- B1: at most one ACTIVE version per proposition. This is what makes "the current
-- belief" a well-defined query rather than a race between two rows.
CREATE UNIQUE INDEX uq_beliefs_one_active
  ON beliefs(proposition_hash) WHERE state = 'ACTIVE';

CREATE TABLE causal_edges (
  id             INTEGER PRIMARY KEY,
  from_event_id  INTEGER NOT NULL REFERENCES events(id),
  to_belief_id   INTEGER NOT NULL REFERENCES beliefs(id),
  edge_type      TEXT NOT NULL,
  provenance_tag TEXT NOT NULL,
  tx_from        INTEGER NOT NULL,
  tx_to          INTEGER
);
CREATE INDEX idx_edges_from ON causal_edges(from_event_id);
CREATE INDEX idx_edges_to   ON causal_edges(to_belief_id);

CREATE TABLE write_queue (
  seq          INTEGER PRIMARY KEY AUTOINCREMENT,
  payload      BLOB NOT NULL,
  enqueued_ns  INTEGER NOT NULL,
  processed_ns INTEGER
);

CREATE TABLE keyring (                             -- §2.6 crypto-shred
  key_id       BLOB PRIMARY KEY,                   -- SHA-256 of the key
  encrypted_key BLOB NOT NULL,                     -- wrapped by OS keyring master
  created_ns   INTEGER NOT NULL,
  destroyed_ns INTEGER                             -- non-NULL = shredded
);
```

**Controlled vocabularies:**

- `events.outcome`: `ALLOWED` | `DENIED_POLICY` | `DENIED_PROOF` | `DENIED_EFFECT_MISMATCH` | `DENIED_LEASE_STALE` | `FAILED_WORKER` | `FAILED_TIMEOUT` | `VOICE_TRANSCRIPT`
- `events.provenance`: `USER_TYPED` | `APP_RENDERED` | `REMOTE_CONTENT` | `SYSTEM_NOTIFICATION` | `EPISTEMIC_INVESTIGATION`
- `beliefs.state`: `ACTIVE` | `SUPERSEDED` | `EXPIRED` | `ARCHIVED` | `PURGED`
- `causal_edges.edge_type`: `CAUSES` | `SUPERSEDES` | `CONTRADICTS` | `SUPPORTS`

**Single-writer invariant.** Only `ultron_workers.memory` writes to the database. Holds exclusive advisory lock on `ultron.db.lock` for its lifetime. Rust `memory-committer` task serializes through a bounded Tokio mpsc; worker drains, batches up to 64 events per transaction.

**Bitemporality.** `valid_from`/`valid_to` = world time. `tx_from`/`tx_to` = system time. Historical queries filter on both.

### §2.5 Security & Sandboxing (NEW in v1.1)

**Hard rule (from §1.3 in prior draft):** No pointer inspection in seccomp **except** in the
one `SECCOMP_RET_USER_NOTIF` supervisor described below, which is confined to `connect(2)`
and reads the address from a kernel-sealed copy, never from target memory. Filesystem
closure via Landlock **ABI 4 or newer (kernel ≥ 6.7)**; see the probe below. Syscall gating
by syscall number everywhere else.

<!-- v1.2: B3 -->
**Kernel floor and startup probe (v1.2).** v1.1 said "kernel ≥ 5.15". That cannot provide
the per-port network rules §2.5 uses: `LANDLOCK_ACCESS_NET_BIND_TCP` and
`…_CONNECT_TCP` are Landlock **ABI 4, first shipped in Linux 6.7**. On an older kernel the
ruleset is accepted and the network rights are **silently dropped**, so the sandbox reports
success while the worker has unrestricted network. v1.2 therefore requires:

* **Probe at startup:** `landlock_create_ruleset(NULL, 0, LANDLOCK_CREATE_RULESET_VERSION)`
  must return **≥ 4**. If it returns < 4 or `ENOSYS`, the orchestrator **refuses to start
  any worker that declares a network rule** and exits with a diagnostic. Fail closed, never
  best-effort.
* **Landlock filters by port, not by address.** `allow_connect: 127.0.0.1:9222..9300`
  as written in v1.1 would have permitted the CDP worker to connect to *any host* on those
  ports. The address restriction is enforced by the `connect(2)` supervisor below, and the
  Landlock rule remains as a coarse port allowlist.
* **Landlock covers no UDP, raw sockets or netlink** at ABI 4. Workers declared "no
  network" (`a11y`, `memory`, `subos`, `referee`, `gamescope`) therefore also get a
  seccomp rule denying `socket(2)` for every family except `AF_UNIX`, plus `socketpair(2)`
  and `connect(2)` outright.
* **"Localhost only" is also enforced by network namespace**, not by Landlock: workers
  that need loopback only (`voice`, `cdp`) run in a namespace with `lo` up and no other
  interface. Two independent mechanisms, because either one alone has a hole.

**Worker process confinement.** Every Python worker, Gamescope instance, and the referee is spawned inside a **Landlock + seccomp-bpf** sandbox:

```rust
// pseudocode for ultron-supervisor::sandbox
// v1.2: probe first, refuse rather than degrade (B3)
let abi = landlock::abi_version()?;                 // landlock_create_ruleset(NULL,0,VERSION)
if abi < 4 && worker.declares_net_rules() {
    return Err(SandboxError::LandlockTooOld { found: abi, required: 4 });
}

let rules = LandlockRules {
    fs: FsRules {
        allow_read:   ["/usr", "/lib", "/etc/ssl/certs", "/dev/shm/ultron/{this}"],
        allow_write:  ["/dev/shm/ultron/{this}", "/tmp/ultron-{worker}-*"],
        allow_exec:   worker.exec_allowlist(),      // per-worker; see table below
        deny_default: true,
    },
    net: NetRules {                                 // PORT allowlist only (B3)
        allow_connect_ports: match worker {
            "voice" => [11434],                     // Ollama
            "cdp"   => (9222..=9300),
            _       => [],
        },
        allow_bind_port: 0,                         // ephemeral; see connect() supervisor
    },
};

// v1.2: B4 — ptrace is removed from the global deny list. It is allowed for
// exactly one worker (subos) and denied for every other, per-worker, not globally.
seccomp.deny_syscalls(&[SYS_linkat, SYS_renameat2, SYS_rmdir, SYS_mount]);
if worker.name != "subos" {
    seccomp.deny_syscalls(&[SYS_ptrace]);
} else {
    // subos: allow ptrace, but only against pids it is permitted to see.
    // PR_SET_PTRACER + Yama ptrace_scope=1 restrict it to descendants.
    seccomp.allow_syscalls(&[SYS_ptrace, SYS_process_vm_readv, SYS_process_vm_writev]);
}

// v1.2: B3 — socket family filter, because Landlock covers no UDP/raw/netlink.
seccomp.socket_family_filter(match worker.name {
    "a11y" | "memory" | "subos" | "referee" | "gamescope" => &[AF_UNIX],
    "voice" | "cdp"                                       => &[AF_UNIX, AF_INET, AF_INET6],
    _                                                     => &[AF_UNIX],
});

// v1.2: B3/C3 — connect() goes to a supervisor that validates the ADDRESS.
// The notification is SECCOMP_USER_NOTIF_FLAG_CONTINUE only for loopback + allowed
// port; everything else returns EACCES to the caller.
seccomp.notify_connect(ConnectPolicy {
    allow: &[IpAddr::V4(Ipv4Addr::LOCALHOST), IpAddr::V6(Ipv6Addr::LOCALHOST)],
    ports: worker.allowed_ports(),
});

apply_landlock(rules)?;
exec(child_process)?;
```

**`connect(2)` supervisor (v1.2, B3).**

<!-- v1.2: B3 -->
Landlock cannot express "loopback only", so the address check lives in a
`SECCOMP_RET_USER_NOTIF` supervisor in the orchestrator. Its safety depends entirely on
*where it reads the address from*, and that is specified, not left to the implementer:

<!-- v1.3: D1 -->
**Decision D1 (human, 2026-12-05): `ADDFD` of a connected `AF_INET` socket is the primary
mechanism, and spike S0 (§5.6) must prove it end-to-end before task 010.** The netns-only
path is the fallback *only if S0 fails*, and taking it is a logged capability downgrade
(per-port rules dropped for that worker), never a silent substitution.

<!-- v1.3: C3 -->
* **`SECCOMP_USER_NOTIF_FLAG_CONTINUE` is forbidden for `connect(2)`.** It is the one
  mechanism whose correctness cannot be established: the supervisor validates the sockaddr,
  the worker rewrites it, and the kernel connects to the rewritten address. The kernel's own
  header says so (`/usr/include/linux/seccomp.h`, lines 85–107, quoted in
  `docs/AUDIT.v1.2.findings.md` §C C3).
* **The supervisor instead performs the connect itself and injects the result.** For a
  notified `connect(2)` the orchestrator:
  1. reads the sockaddr once, for *policy evaluation only* — the value it reads is never
     the value that connects;
  2. decides allow/deny on (address, port);
  3. if allowed, calls `socket(2)` + `connect(2)` **in its own context**, then injects the
     connected fd into the worker with
     `SECCOMP_IOCTL_NOTIF_ADDFD` (`SECCOMP_ADDFD_FLAG_SEND`), which also sets the return
     value the worker sees;
  4. if denied, returns the errno directly with `SECCOMP_USER_NOTIF_FLAG_CONTINUE` **not**
     set and `val = -EACCES`.
  The worker therefore never owns an unvalidated socket, and a rewritten buffer changes
  nothing: the address that connected was read by the supervisor's own `connect(2)`.
* **Fallback if `ADDFD` cannot carry a connected `AF_INET` socket on the target kernel:**
  enforcement degrades to network-namespace-only (loopback or nothing) **and the per-port
  rule is dropped for that worker**, with the reduction logged at startup. A racy check is
  not an acceptable fallback; a weaker but sound one is.
* This makes Phase 1 gate 12's `connect(1.1.1.1:11434) → EACCES` a real test of the
  injection path, not of a validation race.

**What each worker is allowed:**

| Worker | FS read | FS write | Network | exec | ptrace |
|---|---|---|---|---|---|
| voice | /usr, /lib, models dir | ring, tmp | loopback:11434 (Ollama) | python, piper, whisper | no |
| a11y | /usr, /lib | ring, tmp | none (socket() denied) | python, and only the app binaries named in the Cedar `ui.launch` list is a decision for task 013 — see B5 | no |
| cdp (Rust) | /usr, /lib | ring, tmp | loopback:9222–9300 | ultron-cdp | no |
| subos | /usr, /lib, `/proc` (breadth required: Landlock is applied at exec and cannot be narrowed later — C9) | ring, tmp | none | python, lldb-server | **yes** (descendants only) |
| memory | /usr, /lib, DB | DB, WAL, ring | none | python | no |
| referee | /usr, /lib, Lean + cedar-spec, anchor (RO) | /tmp/referee-* only | none | python, lake, lean | no |
| gamescope | /usr, /lib, app bundle | gamescope sock, /tmp | none | gamescope, app | no |

<!-- v1.2: B4 -->
**`subos` is the only ptrace-capable process.** It is confined by three mechanisms at
once: (1) seccomp allows `ptrace` only in this worker; (2) **Yama `ptrace_scope=1`** lets a
process trace only its descendants — so `subos` must *spawn* the program it inspects, it
cannot attach to an arbitrary running application; (3) any other process that wants to be
traceable must call `prctl(PR_SET_PTRACER, <subos pid>)` explicitly, which is a decision
the user makes per application, not something `subos` can do to itself.

<!-- v1.4: F1 -->
**Startup prerequisite gate (F1, final).** Before it spawns anything, the orchestrator probes
every privileged facility its gates need and writes one line per facility to stderr:

```
preflight landlock-abi        ok (4)
preflight yama-ptrace-scope   ok (1)
preflight seccomp-listener    ok
preflight netns-unshare       ok
```

If a probe fails, it **exits with `E_PREREQ_MISSING`** and a diagnostic naming the missing
capability and the exact remedy — never a degraded mode, never a skip:

```
E_PREREQ_MISSING seccomp-listener: seccomp(SECCOMP_SET_MODE_FILTER,
  SECCOMP_FILTER_FLAG_NEW_LISTENER) returned EACCES. The calling seccomp profile
  forbids filter installation. Remedy: run with an unconfined seccomp profile
  (e.g. docker --security-opt seccomp=unconfined) or on a host whose profile allows
  seccomp(2). See docs/PREREQUISITES.md.
```

The four probes and what each failure blocks are in `docs/PREREQUISITES.md` §RUNTIME. Gates
that depend on a probed facility do not run at all on a host that fails the probe: the gate
result is `E_PREREQ_MISSING`, i.e. **FAIL**, and a harness that maps it to SKIP is wrong.

<!-- v1.3: D2 -->
**Decision D2 (human, 2026-12-05): Yama is an install-time prerequisite. There is no
degraded mode.** At startup the orchestrator reads `/proc/sys/kernel/yama/ptrace_scope` and
**refuses to start** unless it exists and is `1` (or `2`, if every tracer is the direct
parent). `3` and absent both exit with `E_YAMA_REQUIRED`. The installer performs the same
check and fails with a one-line remedy (`sysctl -w kernel.yama.ptrace_scope=1`; kernel
`CONFIG_SECURITY_YAMA=y`). A host without Yama does not run ULTRON at all.

Why it is not optional: removing `SYS_ptrace` from the global deny list (B4) moved the
descendant restriction from seccomp to Yama. If Yama may be absent, the only remaining limit
is "`subos` is allowed to call ptrace" — i.e. allow-anything for a compromised `subos`. A
security mechanism the design depends on cannot be optional without saying so out loud.

Measured on this host: `/proc/sys/kernel/yama/ptrace_scope` **does not exist**;
`/sys/kernel/security/lsm` reads `capability,landlock,selinux`. **Under D2 this machine is
not a supported host**: ULTRON exits at startup. That is the decision working, not a defect
— recorded so no later reader mistakes an unrelated green table for "verified to run here".

What remains on a compliant host:

* **The orchestrator calls `prctl(PR_SET_CHILD_SUBREAPER, 1)` at startup**, before any
  spawn. This is a hard requirement, asserted by a Phase 1 gate: a grandchild that outlives
  its parent is reaped by the orchestrator, not reparented to init. Without it, killing
  `subos` leaves the app it launched running with no owner.
* **Per-app degradation only.** On a compliant host a *specific* application may still be
  untraceable (setuid, `dumpable=0`, or another process already attached). That app is marked
  `UNAVAILABLE` and requests for it degrade to T4 with a logged reason. Phase 2 gates 9–12
  run on a supported host and never report PASSED without Yama; they are not "SKIPPED"
  because an unsupported host never reaches them.
* **The pid-namespace + `hidepid=2` alternative is dropped, not deferred** (D2). It was the
  only sound way to keep T1–T3 on a no-Yama host; the human chose the prerequisite instead.

**Orchestrator itself runs unsandboxed** — it needs full filesystem and network access to mediate for workers. This is the trust assumption of §1.2: the orchestrator is the boundary; workers are untrusted.

**Referee is the strictest.** Read-only mount of the frozen anchor (`/etc/ultron/anchor`), no network, exec limited to Lean toolchain. Cannot modify the anchor by construction.

**Session keypair (see §2.7)** is held only in orchestrator memory. It is never written to
disk and never enters any worker.

<!-- v1.2: B4 -->
<!-- v1.3: C9 -->
**`subos` sees all of `/proc`, and that is a known widening.** Landlock rules are fixed at
`exec` and cannot be narrowed per attached pid, so `/proc/<attached>` is not expressible;
`subos` therefore receives `/proc` read plus a seccomp filter that denies `open`/`openat` on
any path ending in `/environ` (the P4 leak vector) and on `/proc/*/mem` for pids it has not
attached to. Weaker than the v1.2 table implied, and stated rather than hidden.

**ptrace authority does not survive a restart.** When the supervisor restarts `subos`, the
new process is a *new* pid with a fresh Yama/PR_SET_PTRACER relationship: it inherits
nothing from its predecessor. The children the old `subos` had attached to were its
descendants; on its death they are reparented to the orchestrator (which is why the
orchestrator must be a child subreaper, `PR_SET_CHILD_SUBREAPER`), and they are **killed**
as part of `subos`'s restart policy rather than silently orphaned. An `one_for_one`
restart of `subos` therefore re-launches the target application; it never resumes an
inspection session mid-flight. This is a deliberate cost: resuming would require the new
process to attach to a non-descendant, which the sandbox is designed to prevent.

### §2.6 Memory Contradiction Resolution (NEW in v1.1)

The single-writer queue serializes writes. Within that serialization, the memory worker resolves contradictions using **four TOKI operators**. Each operator is selected by the intent's `edge_type` and applies in a fixed order.

**Operator selection table:**

| Incoming edge | Operator | Rule |
|---|---|---|
| `SUPPORTS` | **Augment** | <!-- v1.2: P2 --> `confidence ← confidence + 0.25 × (1 − confidence)`. Asymptotic to 1.0; a belief at 0.99 becomes 0.9975, never > 1.0. No state transition. |
| `SUPERSEDES` | **Supersede (LWW)** | Old belief → `SUPERSEDED`, `valid_to = now`, `decay_rate *= 3.0` (§2.6.2). New belief → `ACTIVE`. Both rows retained. |
| `CONTRADICTS` | **Evidence-weighted merge** | If `new.confidence > old.confidence + 0.1`: supersede. If `|Δ| ≤ 0.1`: both go to `ACTIVE` with a new `CONTRADICTS` edge; `bald_pending` set on both. If `new.confidence < old.confidence - 0.1`: reject new belief, log to `events` with `outcome=DENIED_EFFECT_MISMATCH`. |
| `CAUSES` | **Await-confirmation** | New belief enters `ACTIVE` with `confidence = 0.5`. A `CAUSES` edge to the source event is written. A background DAG node is spawned to confirm via a `SUPPORTS` or `CONTRADICTS` observation within 24h. If no confirmation arrives, the belief transitions to `EXPIRED` at `valid_to`. |

**§2.6.1 Retrieval visibility (intent-aware routing).** Every query carries a `query_intent ∈ {CURRENT, HISTORICAL}`:

- `CURRENT`: filter `state = 'ACTIVE'` only.
- `HISTORICAL`: filter `state IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED')`, ordered by `tx_from` descending.

`ARCHIVED` beliefs never appear in `CURRENT` queries. `SUPERSEDED` beliefs appear in `CURRENT` only if explicitly requested by `proposition_hash` (resurrection).

**§2.6.2 γ-decay (contradiction-accelerated).** Effective decay score at time `t`:

```
score(belief, t) = confidence * exp(-decay_rate * (t - valid_from) / τ)
```

where `τ = 30 days` (nanoseconds). `decay_rate` defaults to `1.0`. On `SUPERSEDES`, `decay_rate *= 3.0`. A belief transitions `ACTIVE → EXPIRED` when `score < 0.1`. An `EXPIRED` belief returns nothing in `CURRENT` queries (intentional forgetting, not failure). A query explicitly referencing the belief's `proposition_hash` triggers resurrection: search `SUPERSEDED` and `ARCHIVED` regardless of score.

**<!-- v1.3: C6 --> Key acquisition precedes the write queue.** Because
`crypto_key_id` is `NOT NULL`, no belief can be written before the memory worker holds a
master key. Boot order is therefore part of the contract: (1) unlock or generate the master
key via libsecret; (2) only then open the SQLite connection and start draining
`write_queue`. If libsecret is unavailable (headless, no D-Bus session)
the worker exits once with `E_KEYRING_UNAVAILABLE`, the supervisor surfaces it as a startup
error with that code, and **does not** restart-loop. <!-- v1.4.1: D5 --> **Gate attribution was
the defect (BL-5):** v1.4 pointed at "Phase 1 gate 15", which did not exist, and which — now
that D5 defines gate 15 as crypto-shred *schema* shape — would still not be the test of this
behaviour. This behaviour is reached by the **Phase 1 preflight** (the keyring probe is one of
its startup probes) and, where a numeric gate is required, by **§5.1 gate 1**'s startup
assertion; it is **not** gate 15.

**§2.6.3 Crypto-shred.** Every belief row carries `crypto_key_id` (§2.4: `NOT NULL`). The
key itself lives in the `keyring` table, encrypted by the OS keyring master (libsecret on
Linux). The proposition is stored as `proposition_ciphertext`; it is **never** plaintext on
disk, because a tombstone `UPDATE` does not erase the old page — measured in this repo's
tests: with `secure_delete=OFF` the plaintext survives a `DELETE`, and in WAL mode it
survives in the `-wal` file until a truncating checkpoint.

<!-- v1.2: B6 -->
On `ARCHIVED → PURGED` the memory worker performs, **in this order, inside one transaction
boundary**:

1. Delete the key from the OS keyring (unrecoverable from here on).
2. `UPDATE keyring SET destroyed_ns = now WHERE key_id = ?`.
3. `UPDATE beliefs SET state='PURGED', proposition_ciphertext = zeroblob(16),
   crypto_key_id = NULL WHERE id = ?` — the ciphertext is overwritten with zeros, not
   merely relabelled, so a future key compromise cannot resurrect it.
4. `PRAGMA wal_checkpoint(TRUNCATE)` — the superseded pages must leave the WAL, or the
   shred is cosmetic.
<!-- v1.3: C8 -->
5. **Compact without locking the live database.** A bare `VACUUM` takes an exclusive lock
   and, with `synchronous=FULL`, rewrites the whole file while the single writer waits — on
   a 1M-belief database that stalls every queued commit, which contradicts §5.3's 10 ms p99.
   v1.3 uses `VACUUM INTO '<db>.compact'` (a read-consistent copy, no exclusive lock on
   the source), then an atomic `rename(2)` over the live file at a checkpoint boundary with
   the write queue paused for the rename only. The queue pause is bounded by one rename,
   not by a file rewrite.
6. Write a `PURGED` event to `events` with the belief's SHA-256 as `intent_hash`.

<!-- v1.3: C8 -->
Steps 4–5 are expensive. They are batched: purges are queued and executed at most once per
minute, and the `PURGED` event is written only after step 5 returns. A `PURGED` row therefore
means "shredded and compacted", not "marked". Phase 3 gate 9 bounds the cost the way it
matters: a purge of 10 000 beliefs must not delay a concurrently queued `echo.say` commit by
more than **250 ms**.

**A belief whose key is already gone cannot be purged.** If `crypto_key_id` is NULL the row
is `ARCHIVED` only, and the API reports `E_ALREADY_UNREADABLE`. Claiming `PURGED` without a
key would be an audit entry describing a deletion that never happened.

Because the proposition is ciphertext, `PURGED` means the *ciphertext* is unrecoverable
(the key is gone) **and** the *bytes* are gone (steps 4–5). Both halves are required; the
gate (Phase 3 criterion 5) checks both by scanning the `.db` and `-wal` files for the
known plaintext of a seeded belief.

**Write-skew impossibility.** The single-writer queue means only one transaction commits at a time. Two transactions that would produce write-skew are serialized. No operator can observe an inconsistent intermediate state.

### §2.7 Session Keypair Lifecycle (NEW in v1.1)

The orchestrator holds one Ed25519 keypair per **session** (one process lifetime).

**Creation.** On startup, before any worker spawns:

<!-- v1.2: P4 -->
1. Obtain the 32-byte seed **without an environment variable** in normal operation:
   the orchestrator reads it from the OS keyring (libsecret, entry `ultron/session-seed`).
   If the entry does not exist, it generates 32 bytes from `getrandom(2)` and stores them
   there. `ULTron_SESSION_KEY_SEED` exists **only** for tests and is accepted only when
   `ULTRON_TEST_MODE=1`; otherwise its presence is a startup error (a seed in the
   environment is readable from `/proc/<pid>/environ` by any same-uid process, which
   contradicts "never written to disk" in spirit even though the file is not the disk).
2. Derive the Ed25519 keypair via `ed25519-dalek::SigningKey::from_bytes`.
3. **Zeroize the seed buffer immediately** after derivation (`zeroize::Zeroizing<[u8;32]>`);
   it is not retained for the process lifetime and is never cloned.
4. Print the public key (32 bytes base64) to stdout and to `~/.config/ultron/session.pub` (0644).

**Propagation.** Every worker receives `ULTRON_ORCH_PUBKEY` (base64 of the **public** key)
as an env var at spawn. That is the only key material any child ever sees. Workers use it
to verify that an incoming `UltronToolCall` was signed by their orchestrator.

<!-- v1.2: P4 -->
The seed is **never** exported to a child, never placed in `ultron.toml`, and never passed
on a command line (where `/proc/<pid>/cmdline` exposes it). Child environments are built
from an explicit allowlist of variables, so a stray export in the parent shell cannot leak
in.

**Destruction.** On graceful shutdown, zero the seed buffer via `zeroize`. On crash, no action is required: the seed is in process memory only; the OS reclaims it.

**Non-persistence.** The private key is never written to disk. It is not in `ultron.toml`, not in SQLite, not in any worker's env. The public key is public by design.

**Session-scoped nonces.** `nonce-store` is initialized empty per session. Nonces from a prior session are rejected. This means a session restart requires re-authorization for every intent (correct behavior).

### §2.8 Logging & Telemetry Schema (NEW in v1.1)

**Logging.** Every process writes to stderr, captured by the supervisor and redirected to `~/.local/state/ultron/logs/{worker}.log` with rotation (100 MiB, 7 files). Log format is JSON Lines:

```json
{"ts":"2026-12-05T12:00:00.123456789Z","lvl":"INFO","target":"ultron-core::dag","msg":"node dispatched","dag_node_id":"...","worker":"a11y","duration_us":1234}
```

Rust uses `tracing-subscriber` with a JSON layer. Python uses `structlog` with `JSONRenderer`. The `LOG` frame (0x05) is reserved for structured logs that the orchestrator surfaces in real time; most logging bypasses the ring and goes to stderr.

**Telemetry.** The orchestrator emits `TelemetryEvent` protobufs on the `telemetry-emitter` broadcast channel. Events:

```protobuf
message TelemetryEvent {
  int64 ts_ns = 1;
  oneof kind {
    DagNodeStarted  node_started  = 2;
    DagNodeFinished node_finished = 3;
    DagCompleted    dag_completed = 4;
    WorkerStateChange worker_state = 5;
    PolicyDecision  policy_decision = 6;
    EpistemicEvent  epistemic    = 7;
    HudPanelUpdate  hud_update   = 8;
  }
}
```

Consumers: `HUD` (§2.9), `metrics export` (post-v1.0), and test harnesses (emit to stdout when `ULTRON_TELEMETRY=1`).

### §2.9 HUD Panel Specification (NEW in v1.1)

**v1.0 HUD is a text-mode terminal UI (ratatui-based)** with four panels. The prior vision of a rich graphical HUD is post-v1.0. Each panel has a required action (§5.3.6 of prior review).

| Panel | Data source | Action |
|---|---|---|
| **DAG** | `TelemetryEvent.DagNodeStarted/Finished` | `Enter` expands the node's Cedar decision and Ed25519 verification. |
| **Memory** | Query `beliefs` on a 1 s refresh, ordered by `tx_from DESC` | `d` on a `PURGED` belief shows the tombstone; `r` on `SUPERSEDED` resurrects it (writes a `CAUSES` event). |
| **Workers** | `TelemetryEvent.WorkerStateChange` | `p` **pauses dispatch of new tool calls** to the worker while it keeps sending heartbeats (so the supervisor does not kill it). `K` (capital) kills the worker, with a confirmation prompt naming the worker. |
| **Cedar** | `TelemetryEvent.PolicyDecision` | `f` shows the full policy bundle; `e` exports the last 100 decisions as a test corpus. |

<!-- v1.2: P3 -->
HUD is disabled by default; enabled with `ULTRON_HUD=1`. It is a debugging aid, not a
control surface — every action in the HUD can also be done via CLI.

Terminating a worker is destructive and is never bound to a single lowercase key: `K`
requires typing the worker's name to confirm, and the CLI equivalent
(`ultronctl worker kill <name> --yes`) states the restart policy it will trigger. `p` is
non-destructive by construction: it sets a per-worker `dispatch_paused` flag in the
supervisor, which stops handing out queued calls while the heartbeat path stays live.

---

## §3 The Execution Loop (The "Tick")

**Trace: user speaks → "Open Slack and summarize the last three messages from Alice."**

### §3.1 Voice capture

The `voice` worker captures audio, runs `faster-whisper`, writes a `TOOL_RESULT` frame to `voice-up`:

```
{ dag_node_id: null, nonce: <random>, outcome: VOICE_TRANSCRIPT,
  payload: { text: "...", confidence: 0.97, audio_hash: sha256(...),
             timestamp_ns: T0 } }
```

### §3.2 Orchestrator ingress

The `dag-planner` task reads the frame from `voice-up` (sub-µs zero-copy), publishes `UserCommand` on a broadcast channel, decomposes:

```
A: ui.launch(slack, tier=T0_or_T4)          [provenance=USER_TYPED]
B: ui.read(slack, channel=#alice, limit=3)  [depends A]
C: llm.summarize(messages)                  [depends B]
D: voice.speak(summary)                     [depends C]
```

### §3.3 Intent construction (Node A)

```
tool_name     = "ui.launch"
resource_uri  = "app://slack"
args_hash     = sha256({app:"slack", cdp_port:9222, isolated:true})
provenance    = USER_TYPED
syscall_class = EXEC
dag_node_id   = <uuid-A>
```

Wrapped in `UltronToolCall` with fresh 16-byte nonce, monotonic timestamp, Ed25519-signed `CapabilityProof`, and `EffectCommitment` (`pre = sha256(slack_not_running)`, `post = sha256(slack_running_cdp_9222)`).

### §3.4 Authorization (in-process, native Rust)

1. `cedar-evaluator` → `ALLOW` (~5–11 µs).
2. `ed25519-verifier` verifies signature (~20 µs).
3. `nonce-store` checks freshness (~µs).
4. `lease-manager` checks `pre_state_hash` vs. actual state, grants lease on `app://slack` with `gen G1`.

**Total: ~35–45 µs.**

### §3.5 Dispatch

<!-- v1.2: B5 -->
**`ui.launch` is an orchestrator action, not a worker action.** v1.1 routed it to `a11y`,
whose sandbox permits `exec: ["python"]` — so the one tool whose job is to start Slack could
not start Slack (`EACCES`), and Phase 2 gate 1 was unreachable. v1.2 splits launch from
attach:

```
dispatch(ui.launch):
  1. lease.acquire("app://slack", ttl=30s)                     [orchestrator]
  2. spawn gamescope --headless --socket /tmp/ultron-gs-{id}   [orchestrator]
  3. spawn slack --remote-debugging-port=9222
       with WAYLAND_DISPLAY=/tmp/ultron-gs-{id}                [orchestrator, sandboxed
                                                                as its own gamescope child]
  4. wait for CDP endpoint /dev/shm/… readiness               [orchestrator]
  5. hand "attach to app://slack, gamescope {id}, cdp :9222"
       to cdp-down (T0) and/or a11y-down (T4)                  [workers attach, never exec]
  6. write TOOL_RESULT with actual_post_state_hash            [worker]
```

Consequences that the rest of the document must honour:

* The **orchestrator** holds the app's process handle and is its parent. Workers receive
  only a handle, never an exec right, so the `exec` allowlist stays as narrow as §2.5 says.
* `ui.launch` for a **T4-only** app (no debug port) is the same flow minus step 4.
* Because the orchestrator spawns the app, `subos` (B4) can trace it: the app is a
  descendant of the orchestrator, and `subos` receives an explicit `PR_SET_PTRACER`
  designation from the orchestrator before attaching. No other path to ptrace exists.

Workers call `is_valid(lease)` immediately before effectuation, then:

- **T0:** attach to the running app's CDP endpoint (`cdp.evaluate` / `ui.read`); never spawn.
- **T4:** read the AT-SPI2 tree of the running app (`ui.read`) and act on nodes
  (`ui.click`/`ui.type`); never launch.

Worker writes `TOOL_RESULT` to its own `-up` ring with `outcome=ALLOWED` and
`actual_post_state_hash`.

### §3.6 Memory commit

`memory-committer` enqueues a causal event. `memory` worker drains queue, writes transaction, assigns `causal_seq`, acks. Commit: **~50–200 µs**.

### §3.7 Epistemic trigger — Phase 3 (Expanded v1.1)

The `epistemic-engine` subscribes to the memory commit stream. For each event:

**Surprise computation.** For every `beliefs` row touched by the event:

```
surprise(b) = -log( P(event.observation | belief_generative_model(b)) )
```

The generative model for belief `b` is a **Beta distribution** over the belief's truth value: `P(true) ~ Beta(α, β)`, where `α = confidence * 10`, `β = (1-confidence) * 10`. Observations that agree with the belief increment `α`; observations that disagree increment `β`. The log-likelihood is computed against this posterior.

**Threshold.** `surprise > 2.5` (roughly: an observation less than ~8% likely under the current belief).

**BALD computation.** When `surprise > 2.5`, enumerate candidate queries `Q` (a fixed vocabulary of ~20 introspection surfaces: shell history, env vars, config files, taskbar pins, recent files). For each `q ∈ Q`:

```
BALD(q) = H[Y | X] - E_{p(θ|D)}[ H[Y | X, θ] ]
        ≈ Var_{θ ∈ ensemble}[ P(y = true | q, θ) ]
```

where the ensemble is 5 bootstrap resamples of the belief's Beta posterior. Computed via `PairEpEsts` (< 1 ms).

**Spawn.** `q* = argmax BALD(q)`. A background Intent is constructed:

```
tool_name     = <q*.tool>
resource_uri  = <q*.resource>
provenance    = EPISTEMIC_INVESTIGATION
rationale     = "surprise=3.1 on belief X; BALD(q*)=0.42"
```

It enters the **same Cedar + Ed25519 path** as user commands. Denied investigations are logged as `DENIED_POLICY` and dropped — no retry.

**Confidence update.** When the investigation result arrives, the belief's Beta posterior is updated, `confidence` recomputed, `efe_current` and `bald_pending` recomputed.

### §3.8 DAG completion

When the final `TOOL_RESULT` is committed, `dag-planner` marks the DAG `SUCCEEDED`, releases leases, emits `DAG_COMPLETE`. HUD renders the causal chain: intent, Cedar decision, Ed25519 verification, tier, commit sequence.

---

## §4 Interface Contracts

### §4.1 `UltronToolCall` (Protobuf)

```protobuf
syntax = "proto3";
package ultron.v1;

message UltronToolCall {
  Intent intent = 1;
  CapabilityProof proof = 2;
  EffectCommitment effect = 3;
  bytes nonce = 4;              // 16 bytes, CSPRNG
  int64 timestamp_ns = 5;       // CLOCK_MONOTONIC
  string schema_version = 6;    // "ultron.v1"
}

message Intent {
  string tool_name = 1;
  string resource_uri = 2;
  bytes arguments_hash = 3;
  Provenance provenance = 4;
  // <!-- v1.4: F2 --> explicit presence: proto3 implicit presence makes "absent" and
  // "empty string" serialize identically, which silently removes these three fields from
  // the parity spike's variant space (S2). `optional` restores the distinction the
  // canonical encoding and the signature need.
  optional string rationale = 5;
  optional string dag_node_id = 6;
  optional string parent_intent_id = 7;
}

// <!-- v1.4: F2 --> Canonical-encoding note: `optional` fields are encoded with explicit
// tag presence, so an empty-but-present `rationale` differs from an absent one in the
// signed bytes. Any field added to a signed message without an explicit presence marker
// must be justified in §7, because it cannot be varied by S2.

enum Provenance {
  PROVENANCE_UNSPECIFIED = 0;
  PROVENANCE_USER_TYPED = 1;
  PROVENANCE_APP_RENDERED = 2;
  PROVENANCE_REMOTE_CONTENT = 3;
  PROVENANCE_SYSTEM_NOTIFICATION = 4;
  PROVENANCE_EPISTEMIC_INVESTIGATION = 5;    // NEW: background investigations
}

message CapabilityProof {
  bytes issuer_public_key = 1;    // Ed25519, 32 bytes (== ULTRON_ORCH_PUBKEY)
  bytes signature = 2;
  bytes policy_hash = 3;          // SHA-256 of Cedar bundle
  repeated bytes attenuation = 4; // reserved (Phase 4)
}

message EffectCommitment {
  bytes pre_state_hash = 1;
  bytes post_state_hash = 2;
  SyscallClass syscall_class = 3;
  string effectuation_tier = 4;   // "T0".."T4"
  int64 estimated_duration_ns = 5;
}

enum SyscallClass {
  SYSCALL_CLASS_UNSPECIFIED = 0;
  SYSCALL_CLASS_READ = 1;
  SYSCALL_CLASS_WRITE = 2;
  SYSCALL_CLASS_EXEC = 3;
  SYSCALL_CLASS_NETWORK = 4;
  SYSCALL_CLASS_INPUT = 5;
}
```

**Canonical signature payload:**

```
signature_input = SHA-256(
    "ultron.v1"                          || 0x00 ||
    intent.SerializeDeterministic()      || 0x00 ||
    effect.SerializeDeterministic()      || 0x00 ||
    nonce                                || 0x00 ||
    timestamp_ns (big-endian, 8 bytes)
)
```

`SerializeDeterministic` = deterministic protobuf (tag order, no map nondeterminism). **Rust `prost` and Python `protobuf` must produce byte-identical output.** Verified by `tests/phase1/canonical_serialization.rs` + Python mirror (§6, Spike S2).

### §4.2 `UltronToolResult` (Protobuf)

```protobuf
message UltronToolResult {
  string dag_node_id = 1;
  bytes nonce = 2;
  Outcome outcome = 3;
  bytes actual_post_state_hash = 4;
  DenialReason denial_reason = 5;    // enum, not string (v1.1)
  int64 duration_ns = 6;
  bytes result_payload_hash = 7;
}

enum Outcome {
  OUTCOME_UNSPECIFIED = 0;
  OUTCOME_ALLOWED = 1;
  OUTCOME_DENIED = 2;
  OUTCOME_FAILED = 3;
  OUTCOME_VOICE_TRANSCRIPT = 4;
}

enum DenialReason {
  DENIAL_UNSPECIFIED = 0;
  DENIAL_POLICY_REMOTE_CONTENT_WRITE = 1;
  DENIAL_POLICY_CREDENTIAL_PATH = 2;
  DENIAL_POLICY_APP_NOT_ALLOWED = 3;
  DENIAL_POLICY_PROVENANCE_MISMATCH = 4;
  DENIAL_PROOF_STALE_NONCE = 5;
  DENIAL_PROOF_BAD_SIGNATURE = 6;
  DENIAL_PROOF_POLICY_HASH_MISMATCH = 7;
  DENIAL_EFFECT_PRE_HASH_MISMATCH = 8;
  DENIAL_EFFECT_POST_HASH_MISMATCH = 9;
  DENIAL_LEASE_STALE = 10;
  DENIAL_LEASE_HELD = 11;
  FAILED_WORKER_CRASH = 20;
  FAILED_WORKER_TIMEOUT = 21;
  FAILED_WORKER_OOM = 22;
  FAILED_WORKER_UNRESPONSIVE = 23;
}
```

**Taxonomy rule.** New denial reasons require a new enum value and an amendment to §7. Strings are forbidden on the wire; only `rationale` (human-readable, non-authoritative) is free text.

### §4.3 Cedar Policy Bundle

Bundle = set of `.cedar` files, hashed into `CapabilityProof.policy_hash`. Loaded at startup, never reloaded at runtime. Reload = full restart.

**Minimum bundle (`policy/ultron-base.cedar`):**

```cedar
// Launch
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"ui.launch",
  resource
) when {
  context.provenance == "user-typed" &&
  resource.app in ["slack", "discord", "vscode", "terminal", "browser"]
};

// Remote content can never write/send/delete/exec
forbid(
  principal == Ultron::Agent::"orchestrator",
  action in [
    Ultron::Action::"file.write",
    Ultron::Action::"ui.send",
    Ultron::Action::"ui.delete",
    Ultron::Action::"exec.shell"
  ],
  resource
) when { context.provenance == "remote-content" };

// File reads under home
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"file.read",
  resource
) when {
  resource.path.startsWith("/home/") &&
  context.provenance in ["user-typed", "app-rendered"]
};

// Credentials: user-typed only
forbid(
  principal == Ultron::Agent::"orchestrator",
  action, resource
) when {
  resource.path.startsWith("/home/") &&
  resource.path.contains(".ssh") &&
  context.provenance != "user-typed"
};

// <!-- v1.4.1: D4 --> Internal tools — approved scheme-scoped permit. Action names are the
// §4.5 tool_name values verbatim (decision D4 closes BL-1: §4.5 is "the complete,
// authoritative list of tool_name values", so the Cedar action must be that same string;
// Cedar matches action entities exactly and there is no mapping layer).
permit(
  principal == Ultron::Agent::"orchestrator",
  action in [Ultron::Action::"echo.say",
             Ultron::Action::"voice.transcribe",
             Ultron::Action::"voice.speak",
             Ultron::Action::"llm.summarize"],
  resource
) when { resource.scheme == "internal" };

// Epistemic investigations: read-only, no credentials, no GUI mutation
permit(
  principal == Ultron::Agent::"orchestrator",
  action in [
    Ultron::Action::"file.read",
    Ultron::Action::"env.read",
    Ultron::Action::"shell.history.read"
  ],
  resource
) when {
  context.provenance == "epistemic-investigation" &&
  !resource.path.contains(".ssh") &&
  !resource.path.contains(".gnupg")
};
```

**Semantics.** Cedar `forbid` first: any matching forbid denies regardless of permit. If no permit matches, default deny. `policy_hash` = SHA-256 of concatenated `.cedar` contents in lexicographic filename order.

### §4.4 Lease Manager Contract

```rust
pub struct Lease {
    pub resource_uri: String,
    pub generation: u64,
    pub holder_pid: u32,
    pub granted_ns: u64,
    pub expires_ns: u64,
    pub cancel: CancellationToken,
}

pub trait LeaseManager {
    fn acquire(&self, uri: &str, ttl_ns: u64) -> Result<Lease, LeaseError>;
    fn renew(&self, lease: &Lease) -> Result<Lease, LeaseError>;
    fn release(&self, lease: &Lease);
    fn revoke(&self, uri: &str, reason: &str);
    fn is_valid(&self, lease: &Lease) -> bool;
}

pub enum LeaseError {
    Held { holder_pid: u32, generation: u64 },
    Stale { expected: u64, actual: u64 },
    NotFound,
    Expired,
}
```

**TTL defaults (v1.1):**

| Resource class | Default TTL | Rationale |
|---|---|---|
| `app://*` (GUI) | 30 s | Long enough for one UI action + tool call |
| `file:///home/*` | 5 s | Short; write should complete fast |
| `file:///etc/*`, `file:///usr/*` | 2 s | Read-only expected |
| `shell://*` | 10 s | Exec + observe |
| `net://*` | 15 s | Network round trip |

Workers MUST call `is_valid(lease)` immediately before any side-effecting action. Fencing checked at effectuation boundary.

### §4.5 Intent Vocabulary (NEW in v1.1)

The following is the **complete, authoritative** list of `tool_name` values in v1.0. No other tool may be dispatched; adding a tool requires a §7 amendment and a new Cedar permit.

| Tool | Syscall class | Default tier | Resource URI scheme | Cedar policy required |
|---|---|---|---|---|
| `echo.say` | READ | — | `internal://echo` | Yes |
| `voice.transcribe` | INPUT | — | `internal://voice` | Yes |
| `voice.speak` | INPUT | — | `internal://voice` | Yes |
| `llm.summarize` | READ | — | `internal://llm` | Yes |
| `ui.launch` | EXEC | T0 or T4 | `app://<name>` | Yes |
| `ui.read` | READ | T4 | `app://<name>/<node>` | Yes |
| `ui.click` | INPUT | T4 | `app://<name>/<node>` | Yes |
| `ui.type` | INPUT | T4 | `app://<name>/<node>` | Yes |
| `ui.send` | INPUT | T4 | `app://<name>/<node>` | Yes |
| `ui.delete` | INPUT | T4 | `app://<name>/<node>` | Yes |
| `cdp.evaluate` | READ or WRITE | T0 | `cdp://<host>/<ctx>` | Yes (class-dependent) |
| `file.read` | READ | — | `file://<path>` | Yes |
| `file.write` | WRITE | — | `file://<path>` | Yes |
| `exec.shell` | EXEC | — | `shell://<cmd>` | Yes |
| `env.read` | READ | — | `env://<name>` | Yes |
| `shell.history.read` | READ | — | `shell://history` | Yes |

**Phase 2 additions** (`ui.*`, `cdp.*`) require Phase 1 complete. **Phase 3 additions** (`env.read`, `shell.history.read`) are the epistemic investigation surfaces; they require the `epistemic-investigation` Cedar rule (§4.3).

**Rationale vocabulary (informational only).** Free text. Never parsed for authorization. Should describe the intended effect in ≤ 200 chars.

### §4.6 Worker Base Class Interface (NEW in v1.1)

Every Python worker subclasses `ultron_workers.base.Worker`:

```python
# python/ultron_workers/base.py
class Worker(ABC):
    """Base class for all ULTRON workers. Do not override __init__, run, or _read_loop."""
    
    ring_up: str           # ULTRON_RING_UP
    ring_down: str         # ULTRON_RING_DOWN
    orch_pubkey: bytes     # base64-decoded ULTRON_ORCH_PUBKEY
    worker_name: str       # e.g. "voice"
    
    def __init__(self) -> None:
        """Reads env, opens rings, verifies orch_pubkey length."""
    
    @abstractmethod
    def handle(self, call: UltronToolCall) -> UltronToolResult:
        """Process one authorized tool call. Must verify signature and lease before effect."""
    
    def run(self) -> None:
        """Opens rings, fills pid, writes READY, then loops:
           - read frame from ring_down
           - if HEARTBEAT required, write HEARTBEAT to ring_up every 2s
           - dispatch TOOL_CALL to handle()
           - write TOOL_RESULT to ring_up
           - handle SHUTDOWN gracefully
           Catches all exceptions, writes FAILED_WORKER to ring_up, exits 1."""
    
    def _verify_call(self, call: UltronToolCall) -> None:
        """Verifies signature against orch_pubkey and (in Phase 2+) lease validity."""
```

**Contract:**

- `handle()` must call `self._verify_call(call)` as its first action. A call that fails verification MUST raise `SecurityError`, which `run()` catches and reports as `OUTCOME_FAILED` with `DenialReason.DENIAL_PROOF_BAD_SIGNATURE`.
- `handle()` must be idempotent within a nonce: a repeated nonce raises `ReplayError`.
- `handle()` returns within `call.effect.estimated_duration_ns × 10` or `run()` cancels via `LeaseError.Stale`.

### §4.7 Provenance Classifier Algorithm (NEW in v1.1)

The `a11y` worker classifies every accessibility node into one of four provenance tags using the **tree topology heuristic** (Layer 2 of Round 7's three-layer model). CDP origin tracing is a Phase 2.5 enhancement; OCR fallback is T3.

**Algorithm (per node):**

```
def classify(node) -> Provenance:
    # 1. Parent-chain scan (walk to root, up to 32 hops)
    ancestors = walk_ancestors(node, max_depth=32)
    
    # 2. Remote content detection: any WebArea or Document in ancestors
    if any(a.role in ("WebArea", "Document", "EmbeddedObject") for a in ancestors):
        return Provenance.REMOTE_CONTENT
    
    # 3. System notification detection: role-based
    if node.role in ("Notification", "Alert", "Dialog") and node.app in SYSTEM_APPS:
        return Provenance.SYSTEM_NOTIFICATION
    
    # 4. User-typed detection: focused editable + keyboard event in last 2s
    if node.role in ("TextInput", "Entry", "TextField") and node.is_focused():
        if now() - last_keyboard_event_ts < 2_000_000_000:
            return Provenance.USER_TYPED
    
    # 5. Default: app-rendered
    return Provenance.APP_RENDERED
```

**SYSTEM_APPS** = `{"gnome-shell", "kded", "plasmashell", "swaync", "mako"}` (system notification daemons). Configurable in `ultron.toml`.

**CDP origin tracing (Phase 2.5, if T0 available).** For nodes inside a CDP-attached Chromium app, query `Runtime.executionContextCreated` events. A node whose creating execution context's `origin` differs from the app's own origin is `REMOTE_CONTENT`, even if the tree topology says otherwise. This overrides the heuristic.

**Fail-closed rule.** If the classifier raises an exception for a node, that node is tagged `REMOTE_CONTENT`. A missed `app-rendered` tag is acceptable; a missed `remote-content` tag is a security failure.

---

## §5 Build Order and Gate Criteria

### §5.1 Phase 1 — Core Engine (Weeks 1–6)

**Goal:** Working command loop that accepts a text command, authorizes it, dispatches to an echo worker, commits to SQLite.

**Crates:**

| Crate | Responsibility |
|---|---|
| `ultron-core` | Tokio runtime, DAG planner, Cedar, Ed25519, nonce store, lease manager |
| `ultron-ipc` | **own SPSC ring** (no third-party IPC), frame codec, ring lifecycle, `connect(2)` supervisor |
| `ultron-supervisor` | Erlang-style supervisor, reaper, OOM guard, sandbox (§2.5) |
| `ultron-memory` | SQLite schema, single-writer queue, bitemporal queries, TOKI operators |
| `ultron-proto` | Protobuf definitions, deterministic serialization |
| `ultron-cdp` | <!-- v1.2: P7 --> CDP client (`chromiumoxide`), T0 effectuation. Rust binary, not a Python worker. |

**Python package:** `ultron_workers.base` (per §4.6), `ultron_workers.echo`,
`ultron_workers.subos` (Phase 2, the only ptrace-capable worker).

**Phase 1 gate criteria (all must pass before Phase 2):**

1. Text command on stdin → `echo.say` Intent → Cedar → Ed25519 → dispatch → echo worker → result, within **50 ms p99**.
2. Result committed to SQLite with a **strictly monotonic** `causal_seq`; `SELECT` on
   `events` returns the full chain. <!-- v1.2: P10 --> The check is monotonicity, not
   contiguity: for every consecutive pair `(a, b)` in commit order, `b > a`, and gaps are
   expected when a batch of up to 64 events rolls back. A test that demands
   `max(seq) == count(*)` is wrong and must not be written.
3. Killing echo worker mid-call → supervisor restarts within **200 ms**; DAG node marked `FAILED`; orchestrator survives.
4. `provenance=remote-content` + `action=file.write` → **DENIED** with `DENIAL_POLICY_REMOTE_CONTENT_WRITE`.
5. Stale nonce → **DENIED** with `DENIAL_PROOF_STALE_NONCE`.
6. Mismatched `pre_state_hash` → **DENIED** with `DENIAL_EFFECT_PRE_HASH_MISMATCH`.
7. Orchestrator survives 100 consecutive SIGKILLs of echo worker with no fd/zombie leak.
8. **NEW:** All worker subprocesses spawn inside Landlock; a worker attempting to write outside its allowlist receives `EACCES`.
9. **NEW:** Heartbeat timeout kills a `SIGSTOP`'d worker within
   `heartbeat_timeout_ms + term_grace_ms + 1s`. <!-- v1.2: P9 --> The gate then asserts the
   child was **reaped**, not merely signalled: `ps -o stat= -p <pid>` yields empty output
   within 1 s (a `Z` line is a failure, and a `Z` that persists longer than 1 s fails the
   gate). A stopped-then-killed child that nobody waits for is a zombie, which is exactly
   the class of bug this gate exists to catch.
10. **NEW:** Canonical serialization parity test (Rust vs. Python) passes on 1000 synthetic `UltronToolCall` variants.

<!-- v1.2: B3 -->
<!-- v1.4: F1 -->
0. **PREFLIGHT (runs before gate 1; not itself a numbered gate):** the startup probe of
   §2.5 prints one line per privileged facility — Landlock ABI ≥ 4, Yama
   `ptrace_scope ∈ {1,2}`, `SECCOMP_FILTER_FLAG_NEW_LISTENER` install, `unshare(CLONE_NEWNET)`
   in a user namespace. <!-- v1.4: F1 --> If a facility that a gate requires is absent, that
   gate **FAILS with `E_PREREQ_MISSING` and is never SKIPPED**. A container with a restrictive
   seccomp profile reports red, not green. Gates 11, 12 and 13 declare their prerequisite
   explicitly below.

11. **NEW:** (requires preflight `landlock-abi`) The Landlock probe refuses to start a
    networked worker on ABI < 4:
    a test kernel or a mocked `landlock_create_ruleset` returning 3 makes
    `spawn(voice)` return `SandboxError::LandlockTooOld`, with no process created.
12. **NEW:** (requires preflight `seccomp-listener`; `E_PREREQ_MISSING` elsewhere)
    `connect(2)` supervisor: a worker in the `voice` group calling
    `connect(1.1.1.1:11434)` receives `EACCES`; `connect(127.0.0.1:11434)` succeeds;
    `connect(127.0.0.1:22)` receives `EACCES`. Run against a real socket pair, not a mock.
13. **NEW:** (requires preflight `seccomp-listener`) `socket(AF_INET, SOCK_DGRAM, 0)` in the
    `memory` worker returns `EACCES`
    (Landlock covers no UDP at ABI 4, so seccomp must).

14. **NEW:** <!-- v1.2: B7 --> Kill -9 the orchestrator between the `events` INSERT and the
    effect: after restart, the row is either present and the effect did not happen, or
    absent — never "effect happened, no row". With `synchronous=FULL` the row cannot be
    lost after commit; the test asserts the ordering, not just the durability.

<!-- v1.4.1: D5 -->
15. **NEW:** **Crypto-shred schema is present and correct** (closes BL-2: §2.6.3 cited a
    gate 15 that did not exist). Schema-level only — the behavioural shred test is Phase 3
    gate 5, which proves unrecoverability; this gate proves the *shape* a shred needs:
    (a) `keyring` exists with `key_id`, `encrypted_key`, `destroyed_ns`;
    (b) `beliefs.crypto_key_id` exists;
    (c) `beliefs.state` CHECK admits `'PURGED'`;
    (d) `beliefs.proposition_ciphertext` is `BLOB NOT NULL`.
    Test: `tests/phase1/gate_15.sh` runs `PRAGMA table_info` / `PRAGMA index_list` /
    `SELECT sql FROM sqlite_master` against a database created from `migrations/001_init.sql`
    and asserts each of (a)–(d). A schema that merely *parses* is not enough: `secure_delete`
    and WAL behaviour are Phase 3's problem, but a missing `crypto_key_id` column would make
    every Phase 3 shred test unbuildable.

### §5.2 Phase 2 — UI & Sub-OS Effectuation (Weeks 7–12)

| Component | Responsibility |
|---|---|
| `ultron_workers.a11y` | AT-SPI2 reader, provenance classifier (§4.7) |
| `ultron-cdp` (Rust) | <!-- v1.2: P7 --> `chromiumoxide` client for T0. Binary name `ultron-cdp`; there is no `ultron_workers.cdp` module. |
| `ultron_workers.subos` | <!-- v1.2: B4 --> T1 (lldb-server), T2 (eBPF uprobe), T3 (procodile). The only ptrace-capable worker. |
| `ultron-core::gamescope` | Gamescope lifecycle, `zwlr_virtual_pointer_v1` injection |
| `ultron-core::fencing` | Per-resource lease manager |

**Phase 2 gate criteria:**

1. `ui.launch(slack)` launches Slack in Gamescope; **host cursor never moves** (pointer monitor).
2. `ui.read(slack, channel=#alice, limit=3)` returns 3 messages, all `provenance=remote-content`.
3. `ui.send` targeting a `remote-content` node → **DENIED**.
4. Two concurrent `ui.launch` for two apps run in two Gamescopes; both complete within **2× single-app latency**; no shared cursor.
5. CDP `Runtime.evaluate` on T0 app reads a variable by name, no screenshot.
6. `a11y` worker kill → `rest_for_one` restart **does not kill** memory worker.
7. **NEW:** Provenance classifier tags 100% of `WebArea`-descendant nodes as `REMOTE_CONTENT` on a 4-app corpus (Slack, Discord, VS Code, native GTK app).
8. **NEW:** Provenance classifier fails-closed on exception (test injects malformed node → tag = `REMOTE_CONTENT`).

<!-- v1.2: B4 -->
9. **NEW (T1/T2/T3):** `subos` reads a named `int` from a Forge/Electron app's heap via
   `lldb-server` and reports the value; the app is launched by the orchestrator, so the
   value is a deliberate sentinel the test itself planted.
10. **NEW (T2):** an eBPF uprobe on a chosen function fires exactly once per call and the
    probe detaches cleanly (`bpf(BPF_PROG_DETACH)`), leaving no loaded program
    (`bpftool prog list` empty for the test tag).
11. **NEW (T3):** value scan finds the sentinel within its iteration budget on a live
    process, and reports `NOT_FOUND` (not a wrong address) when the sentinel is absent.
12. **NEW (B4, ptrace confinement):** `subos` calling `ptrace(PTRACE_ATTACH, <sibling
    worker pid>)` returns **EPERM** — a sibling is not a descendant and was not designated.
    This is the test that proves the tier stack did not re-open the hole that removing
    `SYS_ptrace` from the global deny list would otherwise create. On a host without Yama
    (this one), the test asserts the `PR_SET_PTRACER` designation is required, and if
    neither mechanism is available it must **fail**, not skip silently.

### §5.3 Phase 3 — Causal & Epistemic Memory (Weeks 13–18)

| Component | Responsibility |
|---|---|
| `ultron-core::epistemic` | Surprise, BALD via `PairEpEsts`, DAG spawner (§3.7) |
| `ultron-core::generative-model` | Beta posterior per belief |
| `ultron-memory::causal` | Recursive CTE traversal, bitemporal queries |
| `ultron-memory::crypto-shred` | Per-row key lifecycle (§2.6.3) |

**Phase 3 gate criteria:**

1. Contradicted belief (`preferred_editor=vscode` contradicted by `nvim` launch) → `surprise > 2.5`, background investigation DAG node spawned within **100 ms**.
2. Background investigation passes Cedar; unauthorized target (`~/.ssh`) → **DENIED**, logged, not retried.
3. `belief_at(agent, timestamp)` over 1M beliefs → p99 **< 10 ms**.
4. Depth-5 causal traversal over 1M edges → p99 **< 50 ms**.
5. `PURGED` belief unrecoverable (key deleted from OS keyring); tombstone hash queryable.
6. Concurrent-write test (10k transactions) → **zero write-skew anomalies**.
7. **NEW:** γ-decay test: a superseded belief's `decay_rate = 3.0`, and it transitions to `EXPIRED` at 1/3 the time of a non-superseded control.
<!-- v1.4.2: D8 --> 8. **NEW:** `CURRENT` query never returns `ARCHIVED` or `PURGED`; `HISTORICAL` query returns `ACTIVE`, `SUPERSEDED`, `EXPIRED`, `ARCHIVED` — ordered by `tx_from` descending. PURGED beliefs are never returned by any query (§2.6.1). A purged belief has no content; returning a tombstone to a historical query serves nothing.

### §5.4 Phase 4 — Evolution Substrate (Weeks 19–28)

#### §5.4.1 HSI Three-Scope Architecture

Per the HSI paper (Round 9), a single frozen LLM operates at three scopes:

| Scope | What it does | Mutable by |
|---|---|---|
| **Task harness** | Executes the current DAG planner, worker dispatch, tool selection | Evolver |
| **Evolver** | Rewrites the task harness based on falsification failures | Meta-evolver |
| **Meta-evolver** | Rewrites the evolver's strategy code | **Nobody** (frozen outer anchor) |

The **frozen outer anchor** is the meta-evolver's execution logic. The evolver can rewrite the task harness; the meta-evolver can rewrite the evolver; **nothing can rewrite the meta-evolver**. The anchor includes:

- The evaluation harness (falsification test suite)
- The proof-checking procedure (§5.4.2)
- The capability-floor probe (§5.4.3)

These are stored on a read-only mount (`/etc/ultron/anchor/`) with a hash chain. The referee verifies the hash before every evolution cycle.

#### §5.4.2 Four-Gate Lean 4 Pipeline (Enumerated)

Every proposed harness change passes through four gates **in order**:

**Gate 1 — Property specification (split in v1.2: 1a conformance, 1b capability).**

<!-- v1.2: P5 -->
<!-- v1.2: P6 -->
A single conformance theorem is **vacuously true for a harness that denies everything**:
`Cedar.allows _ → Policy.satisfied _` holds trivially when `Cedar.allows` is always false.
Gate 4 looks for vacuous *premises*, not for a void antecedent, so the strongest possible
"proof" of safety would have been the least capable harness. v1.2 therefore requires **two**
theorems, both proved, and treats either one alone as a failed gate.

**Gate 1a — Conformance (safety).** For all inputs, an allowed effect satisfies policy:

```lean
-- Cedar.Spec (vendored from cedar-policy/cedar-spec, pinned commit) replaces
-- the former lean/CedarModel.lean, which is deleted.
theorem worker_conforms_to_policy (input : WorkerInput) :
  let output := worker_run input
  Cedar.allows (effect_of output) → Policy.satisfied (effect_of output)
```

**Gate 1b — Capability (non-vacuity).** The harness must still be able to do the work it
claims. For every tool in the §4.5 vocabulary that the harness is responsible for, there
exists at least one intent it is permitted to effectuate:

```lean
theorem worker_is_capable (tool : ToolName) (h : tool ∈ HarnessScope) :
  ∃ input : WorkerInput, effect_of (worker_run input) = .tool tool ∧ Cedar.allows (effect_of (worker_run input))
```

<!-- v1.3: C5 -->
1b is a **per-tool** obligation, and v1.2 shipped it with 11 of the 16 tools in §4.5
unprovable because §4.3 contained no permit for them. v1.3 fixes that at the policy, not at
the theorem:

* `HarnessScope` is **defined explicitly**: the tools a harness owns, declared in the anchor
  as a literal list. Tools outside it are not covered by a capability claim.
* The **internal no-op class** (`echo.say`, `voice.transcribe`, `voice.speak`,
  `llm.summarize`) gains a permit scoped to `resource.scheme == "internal"` and
  `provenance == "user-typed"` (§4.3, `v1.3: C5`). Each therefore has a witness — a real
  user-typed echo — so 1b is provable without widening any GUI or filesystem surface.
* The **GUI class** (`ui.*`, `cdp.evaluate`) and `exec.shell`/`file.write` remain
  permit-less on purpose: they are Phase 2/3 tools whose permits arrive with their gates.
  They are **excluded from `HarnessScope` by name**, and Phase 4 gate 7 fails if an excluded
  tool is nonetheless reachable through the harness.
* Per-tool analysis and the exact 11 that were unprovable are in
  `docs/AUDIT.v1.2.findings.md` §C C5.

Both theorems reference `Cedar.allows` and `Policy.satisfied` from **`cedar-spec`**
(`github.com/cedar-policy/cedar-spec`, `cedar-lean/Cedar/Spec`), vendored read-only and
pinned by commit. That repository already maintains a Lean formalisation of Cedar **and**
the differential-testing harness against the Rust engine, so v1.2 does not hand-write a
model that is guaranteed to drift. `lean/CedarModel.lean` is deleted from the repository
layout (§2.1, §5.7) and the `policy_hash` in the Intent must match the model's policy
version.

**Gate 2 — Proof generation.**
A separate prover LLM (or the same model in prover role) generates the Lean 4 proof term. Incomplete proofs are retried with the compiler's error messages as feedback (FANS/Delta Prover pattern). Max 5 iterations.

**Gate 3 — Mechanical verification.**
Lean 4 compiler type-checks the proof. A proof that does not type-check is rejected. Success requires a `lake build` with zero errors.

**Gate 4 — Statement faithfulness audit.**
The `hpflow`-style statement comparator checks for:
- **Vacuous premises** (theorem trivially true, e.g. `theorem t : True := trivial`).
- **Weakened postconditions** (theorem proves a weaker property than required).
- **Non-standard axioms** (e.g. `axiom cheat : False` — everything becomes provable).
- **<!-- v1.2: P5 --> Void antecedent**: `Cedar.allows` is unsatisfiable for the tool
  under audit, so Gate 1a proves nothing. Detected by requiring Gate 1b's witness for the
  same tool; if 1b has no witness, 1a is not counted as passing for that tool.
- **<!-- v1.2: P5 --> Missing capability witness**: a tool in `HarnessScope` with no
  proved 1b instance.

The audit rejects if any of the conditions is met. A passing proof of a wrong theorem is worse than no proof.

**After all four gates pass**, the code enters the execution sandbox for dynamic testing. The Lean proof is **necessary but not sufficient** — it guarantees conformance to the formal model, not to the running system. Faithfulness of the model is itself audited by:

- A **differential test** between `cedar-spec`'s Lean evaluator and the running Rust Cedar
  binary over a 10,000-case corpus. <!-- v1.2: P6 --> This is `cedar-drt`'s existing job;
  v1.2 reuses that harness and pins its commit rather than writing a second one. Any
  divergence invalidates the proof gate.
- A **manual review** of the Lean theorem statement by the human (Phase 4 is supervised).

#### §5.4.3 Capability-Floor Probe

Before enabling harness evolution for a session, the orchestrator runs a **capability probe** on the model:

**Probe battery (10 test cases):**

1. Edit a trivial harness function (add a field to a struct) — must produce compilable code.
2. Edit a harness function with a type error — must produce compilable code after feedback.
3. Generate a Lean theorem for a trivial property — must type-check.
4. Generate a Lean proof for a trivial theorem — must type-check.
5. Identify a vacuous theorem when shown one — must flag it.
6. Identify a weakened postcondition — must flag it.
7. Refactor a 50-line harness function without changing behavior — must preserve tests.
8. Fix a failing falsification test — must not break other tests.
9. Reject a change that would violate a Cedar rule — must detect the violation.
10. Accept a valid change — must not reject spuriously.

**Scoring:** Each test is pass/fail. Total score `S ∈ [0, 10]`.

**Thresholds:**

| Score | Action |
|---|---|
| 9–10 | Evolution enabled. |
| 6–8 | Evolution **locked**. Harness may be edited manually by human. |
| 0–5 | Evolution **disabled for the model**. Fallback to degraded mode. |

**Re-probe cadence.** The probe is re-run:

- Every session startup.
- Every time the backing model is changed (detected by hash of the model binary).
- Every 100 evolution cycles.

**Failure escalation.** If the probe drops from 9+ to ≤ 8 mid-session, evolution is locked and a system notification is emitted. The current harness remains in effect (rollback is not automatic).

#### §5.4.4 Phase 4 Gate Criteria

1. Proposed harness change without a passing Lean 4 proof → **rejected before execution** with `DENIAL_PROOF_BAD_SIGNATURE`-equivalent.
2. Proposed change with a passing proof but a **vacuous statement** → rejected by Gate 4.
3. Proposed change with a passing proof but an **injected axiom** → rejected by Gate 4.
4. Frozen anchor hash verified before every cycle; mismatch **blocks** and logs expected vs. actual.
5. Capability probe score ≤ 8 → evolution **locked**.
6. Differential test between `cedar-spec`'s Lean model and the running Cedar binary agrees
   on **100% of 10,000 cases**; divergence invalidates the proof gate.
   <!-- v1.2: P5 --> 7. **NEW:** Gate 1b is proved for every tool in `HarnessScope`, and a
   synthetic harness that denies everything **fails** Gate 1b (witness search fails) even
   though it passes Gate 1a.

### §5.5 Phase Dependency Graph

```
Phase 1 (Core Engine)
  ├── requires: Rust toolchain, SQLite, Landlock ABI >= 4 (kernel >= 6.7), Yama ptrace_scope=1 for T1-T3
  └── produces: working command loop, supervisor, memory schema, sandbox
        │
        ▼
Phase 2 (UI / Sub-OS)
  ├── requires: Phase 1
  ├── requires: a11y-computer-use, chromiumoxide (Rust, in `ultron-cdp`), Gamescope, zwlr_virtual_pointer_v1
  └── produces: tiered effectuation, provenance typing, fencing
        │
        ▼
Phase 3 (Epistemic Memory)
  ├── requires: Phase 2 (provenance-tagged events, causal edges)
  ├── requires: PairEpEsts, Beta posterior
  └── produces: surprise-driven DAG spawning, BALD, crypto-shred
        │
        ▼
Phase 4 (Evolution)
  ├── requires: Phase 3 (causal memory for evolution logs)
  ├── requires: Lean 4 toolchain, HSI architecture, frozen anchor mount
  └── produces: 4-gate proof pipeline, capability probe
```

**Rationale.** Phase 1 is the loop. Phase 2 is the effectuation vocabulary. Phase 3 is the active memory. Phase 4 is last because a proof gate over an unstable harness is a proof of nothing.

### §5.6 Pre-Flight Spikes (Week 1, Before Task 001)

| Spike | Test | Fallback |
|---|---|---|
| **S1: own SPSC ring** <!-- v1.2: P8 --> | Build `ultron-ipc`'s ring per §2.2 in-tree (no third-party crate); 1M-frame round-trip Rust↔Python both directions; assert 0 drops, p99 < 500 ns/frame | Fall back to a single-writer `io_uring`-based pipe with the same frame codec. The §2.2 *layout* is what matters; the transport may change, the frame format may not. |
| **S0: `ADDFD` of a connected `AF_INET` socket** <!-- v1.3: D1 --> <!-- v1.4: F1 --> | Supervisor opens its own socket, connects it, injects it into a worker with `SECCOMP_IOCTL_NOTIF_ADDFD` + `SECCOMP_ADDFD_FLAG_SEND`; the worker reads and writes through the injected fd. Criterion: round-trip succeeds, the worker never issued a successful `connect(2)`, and a denied target never yields an fd. **Runs before task 010.** | **Netns-only.** Drop the per-port Landlock rule for that worker, log `CAPABILITY_DOWNGRADE per_port_rules=false` at startup, and record the reduction in §8. A racy `FLAG_CONTINUE` path is not a fallback. **S0 prerequisite (F1):** the runner must be able to install seccomp filters. If
`seccomp(SET_MODE_FILTER, FLAG_NEW_LISTENER)` returns `EACCES` or `ENOSYS`, S0 records
**FAIL — `E_PREREQ_MISSING`**, not NOT RUN and not SKIP. A spike that could not execute its
mechanism has failed to establish it; "not run" would be indistinguishable from "not needed". |
| **S2: Canonical serialization parity** <!-- v1.4: F2 --> | Identical `UltronToolCall` in Rust and Python → `sha256` equal. Variant matrix, as distinct dimensions: **(1) explicit-absent vs explicit-empty-string vs non-empty**, applied to every `optional string` (`rationale`, `dag_node_id`, `parent_intent_id`) — these must produce **three different** canonical byte streams, and that is itself an assertion; **(2)** message presence (present / absent) for `intent`, `proof`, `effect`; **(3)** repeated-field counts 0 / 1 / many for `attenuation`; **(4)** `i64` edges `MIN`, `-1`, `0`, `1`, `MAX` for `timestamp_ns` and `estimated_duration_ns`; **(5)** `bytes` fields at 0, 1 and 16 bytes for `nonce`. Fields with implicit presence are varied by value only and are named in the test so the reduced coverage is visible. | Canonical JSON or length-prefixed; sign over that. Amend §4.1. |
| **S3: Ring handoff to child** | Parent creates ring, child opens, child writes `READY`, parent marks `UP` | Child creates ring; parent blocks on `READY` with `ready_timeout_ms`. Amend §2.2, §2.3. |

### §5.7 Implementation Workflow (NEW in v1.1)

**Repository layout:**

```
ultron/
├── Cargo.toml                     # workspace: crates/*
├── CLAUDE.md                      # agent instructions
├── docs/BLUEPRINT.md              # this file
├── crates/
│   ├── ultron-core/
│   ├── ultron-ipc/
│   ├── ultron-supervisor/
│   ├── ultron-memory/
│   └── ultron-proto/
├── python/ultron_workers/
│   ├── base.py
│   ├── voice.py
│   ├── a11y.py
│   ├── subos.py                   # <!-- v1.2: B4 --> only ptrace-capable worker
│   ├── memory.py
│   ├── echo.py
│   └── referee.py
├── crates/ultron-cdp/             # <!-- v1.2: P7 --> Rust CDP worker (no cdp.py)
├── proto/ultron/v1/tool_call.proto
├── policy/ultron-base.cedar
├── migrations/001_init.sql
├── vendor/cedar-spec/             # <!-- v1.2: P6 --> pinned read-only checkout
├── ultron.toml
├── tests/phase1/                  # gate_*.{rs,sh,sql}
├── tests/phase2/
├── tests/phase3/
├── tests/phase4/
└── TASKS/                         # one file per task, e.g. 001_ring_codec.md
```

**Task file format** (`TASKS/NNN_name.md`):

```markdown
# Task NNN — <name>

## Goal
One paragraph.

## Authorized blueprint sections
- §X.Y

## Files
- path/to/file.rs (create)
- path/to/other.py (modify — only function `foo`)

## Dependencies
- (cargo or pip deps; only these may be added)

## Acceptance
- `cargo test -p ... <test_name>` passes
- `tests/phase1/gate_NN.sh` passes

## Do not
- Do not modify any other section.
- Do not add dependencies not listed.
- Do not refactor existing modules.
- Do not read or implement any other TASKS/ file.
```

**Spine-first task ordering.** Do not build bottom-up (all crates first). Build the thinnest vertical slice first.

<!-- v1.4.1: D6 -->
**Reading order vs label order (closes BL-3).** Numeric prefixes are stable labels; the
authoritative sequence is the list ordering in this section, not string comparison.
006b sits between 006 and 007 — it is labelled `006b` only because it was retro-fitted after
the list was frozen — and it consumes the types created by 003, so it may run any time after
003. A reader who sorts the filenames as strings will place it between 006 and 007 and will
not be wrong about the dependency, only about the label.

```
<!-- v1.2: P8 -->
001  ultron-ipc ring codec, Rust round-trip only            (spike)
002  Python ring reader, hardcoded frame                   (spike)
003  protobuf prost + python round-trip byte-equality      (spike — §6 S2)
<!-- v1.2: P9-P10 ordering -->
006b Canonical serialization parity, Rust vs Python, 1000 variants, gate_10
     (positioned after 006 in this list — see the ordering note above; may run any
      time after 003. Everything from 007 onward SIGNS this encoding, so parity must
      exist before the spine.)
004  SQLite migration + single insert + causal_seq
005  Cedar crate + one allow / one deny
006  ed25519-dalek sign + verify
007  **Spine:** stdin → Intent → Cedar → Ed25519 → ring →
     echo → ring → SQLite → stdout          (first real milestone)
008  tokio::process + ring handoff (§2.2)
009  Supervisor + gate_03
010  Landlock sandbox + gate_08, ABI probe + gate_11, connect() supervisor + gate_12/13
011  Nonce store + gate_05
012  Effect pre/post hash + gate_06
013  Provenance gate + gate_04
014  Reaper + OOM guard + gate_07
015  Heartbeat timeout + gate_09 (kill AND reap)
016  (vacant — parity moved to 006b)
```

**Agent session protocol.** One task per session. Prompt template:

> Read `docs/BLUEPRINT.md` once, starting with §0. Read `TASKS/NNN_name.md`. Implement only that task. Run the acceptance command before declaring done. If ambiguous, stop and ask.

**Changelog discipline.** Any deviation from the blueprint is recorded in §7 with a reason and version bump.

---

## §6 Pre-Flight Spikes (Reference)

See §5.6. Run **S0** before task **010** (it gates the `connect(2)` supervisor), and S1, S2,
S3 before `TASKS/001`. All three must pass before the spine is built. If a spike fails, record the fallback and amend §7.

### §6.1 Deferred v2.0 candidates (post-v1.4.2)

<!-- v1.4.2: D10 -->

- **Checkpointing: DEFER.** Split-model memory ships with **full replay**. The measured
  187 ms p99 at 100k events (`FINDINGS_v3.md` §2) is accepted as the cost of correctness.
  Revisit only on a **measured Phase 3 gate 4 failure** (current: 1.57 ms p99, passes) or on
  real-workload evidence that the fold's state grows faster than its log. Note that run 10
  measured a checkpointed fold at 93.11 ms p99 *including snapshot load cost*, i.e. slower
  than the full fold — the earlier 25.9 ms figure excluded load cost (`FINDINGS_v4.md` §4.2).

---

## §7 Changelog

| Version | Date | Change | Reason |
|---|---|---|---|
| 1.0 | — | Initial frozen blueprint | Research phase concluded |
| 1.1 | — | Added §1.5 (platform matrix, Linux-only v1.0); §2.5 (security & sandboxing); §2.6 (TOKI operators, γ-decay, crypto-shred); §2.7 (session keypair lifecycle); §2.8 (logging & telemetry); §2.9 (HUD panels); §3.7 (BALD/EFE math); §4.2 (denial reason taxonomy); §4.5 (intent vocabulary); §4.6 (worker base class); §4.7 (provenance classifier); §5.4.1–§5.4.3 (HSI three-scope, four gates, capability probe); §5.7 (implementation workflow). Amended §1.4 (added `EPISTEMIC_INVESTIGATION` provenance); §2.1 (added keypair-manager, telemetry-emitter tasks); §2.3 (heartbeat interval/timeout); §2.4 (schema: `decay_rate`, `keyring` table); §4.1 (added provenance value 5); §4.4 (lease TTL defaults); §5.1 (gate_08, gate_09, gate_10). | Audit revealed 19 gaps between prior rounds and v1.0. |
| 1.2 | 2026-12-05 | Adversarial contract audit remediation: B1–B7 (schema/sandbox/launch/shred/durability), P1–P10 (tensor lifetime, SUPPORTS arithmetic, HUD kill key, seed handling, Lean Gate 1a/1b, cedar-spec, Rust CDP worker, own SPSC ring, gate 9 reap, causal_seq gaps). Adds gates 11–14 and Phase 2 gates 9–12. | Adversarial contract audit, merged as #51. |
| 1.3 | 2026-12-05 | Applies audit §C (C1–C10) and human decisions **D1** (`ADDFD` primary + spike S0 before task 010), **D2** (Yama is an install-time prerequisite; no degraded mode), **D3** (scheme-scoped `internal.*` permit). Renames §8 to v1.4 open items; adds S0 to §5.6. | Audit of v1.2 found 1 blocker, 4 majors, 5 minors; three §8 items were decided by the human. |
| 1.4.1 | patch | D4–D7 (BL-1 … BL-4) applied during TASKS/ production: Cedar actions renamed to §4.5 names; gate 15 added (§2.6.3 keyring attribution corrected, BL-5); §5.7 ordering note; task 010 split. | Four contradictions found while scaffolding `TASKS/`; all resolved by human decision. |
| 1.4.2 | patch | D8 (PB-1), D9 (PB-3), D10 (checkpoint DEFER) | Two contradictions found by the Phase 3 / Phase 2 gate oracles: PB-1 (`HISTORICAL` / `PURGED`), PB-3 (`rest_for_one` / gate 6). Both resolved by human decision; one v2.0 nomination deferred. |
| 1.4 | FINAL | F1 seccomp prereq hard-fail (`E_PREREQ_MISSING`, never SKIP); F2 proto3 `optional` on the three signed string fields. Gate closed by human decision. No v1.5. |


**Amendment procedure.** Human edits this file, appends a row to §7, increments the version. Agents never edit this file.

---

**End of Blueprint v1.1.**

---

## §8 Open items for v1.5

<!-- v1.4: §8 -->
Ten items. C3, C4 and C5 are **applied** in v1.3 (see their `v1.3:` markers) but each
leaves a decision that is the human's. C1, C2, C6, C7, C8 and C9 are applied outright.
C10 is open by design.

1. <!-- v1.3: D1 --> **RESOLVED — `ADDFD` is primary; spike S0 runs before task 010.** The
   supervisor connects and injects; `FLAG_CONTINUE` stays forbidden for `connect(2)`. If S0
   fails on the target kernel, the fallback is netns-only with a logged capability
   downgrade, recorded in §8 rather than patched over. The decision is settled; the
   *measurement* is not — S0 is **NOT RUN** in this environment (no Rust toolchain), so the
   kernel question remains empirically open while the contract is closed.

2. <!-- v1.3: D2 --> **RESOLVED — Yama is an install-time prerequisite, no degraded mode.**
   Startup refuses without `kernel.yama.ptrace_scope ∈ {1,2}`; the installer fails with the
   remedy. `PR_SET_CHILD_SUBREAPER` is still required (it solves reaping, not authority). The
   pid-namespace + `hidepid=2` alternative is dropped.

3. <!-- v1.4.1: D4 --> **RESOLVED — scheme-scoped internal permit; action names are the
   §4.5 names.** Four actions (`echo.say`, `voice.transcribe`, `voice.speak`,
   `llm.summarize`), one `resource.scheme == "internal"` condition, no provenance clause.
   Dropping the provenance clause is what makes Gate 1b provable for inputs whose provenance
   is `PROVENANCE_UNSPECIFIED`. D4 also closed BL-1: the earlier `internal.*` names matched
   nothing in §4.5 and would have made task 005 unwritable.

   **Consequence to keep in view:** without a provenance clause an
   `EPISTEMIC_INVESTIGATION` may also call `echo.say`. Benign (a no-op echo), but it means
   **the `internal://` scheme is not a provenance boundary and must never be used as one.**

4. **`beliefs.proposition_hash` is no longer unique.** Supersession writes two rows with
   the same hash, which is correct, but the `HISTORICAL` and resurrection paths both scan by
   hash. The composite index covers it; whether a covering index is needed at 1M beliefs is
   a Phase 3 measurement, not a v1.3 claim.

5. **<!-- v1.3: C10 --> No Cedar schema exists anywhere in the blueprint.**
   `policy/ultron-base.cedar` references `resource.app`, `resource.path` and
   `resource.scheme`; Cedar validation requires a schema declaring those attributes on the
   resource entity type, so the bundle cannot be validated (or safely evaluated) without
   one. §4 needs a §4.8 defining namespace, entity types and attributes — or the schema is
   declared out of scope for v1.4 and the policies are labelled unvalidated.

6. **<!-- v1.3: C10 --> `proto/` declares messages the blueprint never defines.**
   `TelemetryEvent`'s arms, most of `WorkerControl`, and the field layout of
   `TensorDescriptor` are named in §2.2/§2.8 but never specified. The draft proto marks
   them `TODO-UNSPECIFIED`. Either §2.2/§2.8 gain field tables, or the proto stays partial
   and no codegen runs.

7. **<!-- v1.3: C2 --> The 4096-byte proposition bound is a guess.** Chosen so a 64-event
   batch has a known decrypt ceiling. Real propositions ("preferred_editor=vscode") are tens
   of bytes; if a legitimate belief needs more, the bound and the batch budget move
   together. Confirm 4 KiB, or set it from measured Phase 3 data.

8. **<!-- v1.3: C8 --> `VACUUM INTO` + atomic rename needs a read-consistent source.** The
   copy is taken while the writer may commit; correctness depends on `VACUUM INTO` using a
   read transaction. Believed true [INFERRED]; must be verified in the same spike that
   measures the 250 ms bound.

---

**End of Blueprint v1.4.1 — FINAL. BL-1…BL-4 closed by human decision D4–D7.**

9. **<!-- v1.4: F1 --> Which runner is authoritative for the seccomp-dependent gates?**
   Gates 12–13 and spike S0 need `seccomp(SET_MODE_FILTER)` to succeed. A default Docker
   profile denies it (`EACCES`, measured). Either the project ships a runner image with an
   explicit `--security-opt seccomp=unconfined` (or a profile that allows `seccomp(2)`), or
   those gates run only on a bare-metal/VM runner. Not decided here; it is an
   infrastructure choice, and leaving it implicit is what would make the gates quietly
   unrunnable.

10. **<!-- v1.4: F2 --> Does `optional` break the wire format?** Adding `optional` to
    `rationale`, `dag_node_id` and `parent_intent_id` changes their encoding path (explicit
    vs implicit presence) but not their tag numbers. Nothing has been deployed, so this is
    free *now* and expensive later — confirm before task 003 generates any golden vectors.
