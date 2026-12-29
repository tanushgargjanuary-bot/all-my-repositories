---
title: ULTRON Engineering Blueprint
version: 1.1
status: FROZEN
scope: single-user, single-host, proof-gated agentic operating layer
platform: Linux only (Windows/macOS = post-v1.0)
---

# ULTRON Engineering Blueprint v1.1

**Status: Frozen architecture. This document is the build contract. No alternatives, no open research questions. Where a component does not yet exist, the contract specifies its interface and its phase gate.**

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
│   └── Tachyon rings: /dev/shm/ultron/voice-{up,down}
│
├── [Supervised child] python -m ultron_workers.a11y                   [Phase 2]
│   ├── AT-SPI2 reader
│   ├── Provenance classifier (§4.7)
│   └── Tachyon rings: /dev/shm/ultron/a11y-{up,down}
│
├── [Supervised child] python -m ultron_workers.cdp                    [Phase 2]
│   ├── chromiumoxide client
│   └── Tachyon rings: /dev/shm/ultron/cdp-{up,down}
│
├── [Supervised child] python -m ultron_workers.memory
│   ├── SQLite writer (WAL, single thread)
│   └── Tachyon rings: /dev/shm/ultron/memory-{up,down}
│
├── [Supervised child] gamescope --headless --expose-wayland
│   │                 --socket /tmp/ultron-gs-{id}                    [Phase 2]
│   └── [Supervised child] target-app (WAYLAND_DISPLAY=/tmp/ultron-gs-{id})
│
└── [Supervised child] python -m ultron_workers.referee                [Phase 4]
    ├── Lean 4 toolchain (lake)
    └── Frozen anchor verifier (read-only mount)
```

### §2.2 IPC Topology (Tachyon SPSC Rings)

Each Python worker has two Tachyon single-producer/single-consumer rings:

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

**Tensor passing.** Producer allocates in a shared slab pool (`/dev/shm/ultron/pool`). The `TENSOR` frame carries a DLPack descriptor + pool offset. Consumer reads zero-copy. Producer releases slab after consumer acks via `CONTROL` with `ack_offset`.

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

[supervisor.worker.voice]
command = "python -m ultron_workers.voice"
restart_policy = "one_for_one"
oom_threshold_mb = 1024
ready_timeout_ms = 30000

[supervisor.worker.a11y]
command = "python -m ultron_workers.a11y"
restart_policy = "rest_for_one"
oom_threshold_mb = 2048
ready_timeout_ms = 60000

[supervisor.worker.cdp]
command = "python -m ultron_workers.cdp"
restart_policy = "rest_for_one"
oom_threshold_mb = 2048
ready_timeout_ms = 30000

[supervisor.worker.memory]
command = "python -m ultron_workers.memory"
restart_policy = "one_for_one"
oom_threshold_mb = 512
ready_timeout_ms = 15000
```

**Heartbeat semantics (v1.1).** Each worker writes a `HEARTBEAT` frame every `heartbeat_interval_ms`. The supervisor tracks the wall-clock of the last heartbeat per worker. If `now - last_heartbeat > heartbeat_timeout_ms`, the worker is declared `UNRESPONSIVE` and terminated (`SIGTERM` → grace → `SIGKILL`) per restart policy. A worker that is blocked on a syscall without a heartbeat for 6 s is dead.

**Restart strategies.** `one_for_one` restarts only the failed child. `rest_for_one` restarts the failed child and every child declared after it.

**Zombie prevention.** Every child spawned with `kill_on_drop(true)`. Reaper task calls `waitpid(-1, WNOHANG)` every `reap_interval_ms`.

**OOM guard.** Every `oom_check_interval_ms`, read `/proc/[pid]/status`, check `VmRSS`, kill if exceeds `oom_threshold_mb`.

**Non-blocking semantics.** Restart attempts requeued; supervisor never blocks. A begun handler always completes; kill latency bounded by one handler turn.

### §2.4 SQLite Schema (Frozen, v1.1)

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE events (
  id              INTEGER PRIMARY KEY,
  causal_seq      INTEGER NOT NULL UNIQUE,
  dag_node_id     TEXT NOT NULL,
  intent_hash     BLOB NOT NULL,
  proof_hash      BLOB NOT NULL,
  effect_pre_hash BLOB,
  effect_post_hash BLOB,
  outcome         TEXT NOT NULL,
  timestamp_ns    INTEGER NOT NULL,
  provenance      TEXT NOT NULL
);
CREATE INDEX idx_events_dag ON events(dag_node_id);
CREATE INDEX idx_events_seq ON events(causal_seq);

CREATE TABLE beliefs (
  id               INTEGER PRIMARY KEY,
  proposition_hash BLOB NOT NULL UNIQUE,
  proposition      TEXT NOT NULL,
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
  crypto_key_id    BLOB                            -- NULL unless encrypted; §2.6
);
CREATE INDEX idx_beliefs_state ON beliefs(state, valid_from, valid_to);
CREATE INDEX idx_beliefs_prop  ON beliefs(proposition_hash);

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

**Hard rule (from §1.3 in prior draft):** No pointer inspection in seccomp. Filesystem closure via Landlock (kernel ≥ 5.15 with the `hook_path_link` UAF patch backported). Syscall gating by **syscall number only**.

**Worker process confinement.** Every Python worker, Gamescope instance, and the referee is spawned inside a **Landlock + seccomp-bpf** sandbox:

```rust
// pseudocode for ultron-supervisor::sandbox
let rules = LandlockRules {
    fs: FsRules {
        allow_read:   ["/usr", "/lib", "/etc/ssl/certs", "/dev/shm/ultron/{this}"],
        allow_write:  ["/dev/shm/ultron/{this}", "/tmp/ultron-{worker}-*"],
        allow_exec:   ["/usr/bin/python*", "/usr/bin/gamescope"],
        deny_default: true,
    },
    net: NetRules {
        allow_connect: match worker {
            "voice"  => ["127.0.0.1:11434"],   // Ollama
            "memory" => [],                     // no network
            "cdp"    => ["127.0.0.1:9222..9300"],
            _        => [],
        },
    },
};
seccomp.deny_syscalls(&[SYS_linkat, SYS_renameat2, SYS_rmdir, SYS_mount, SYS_ptrace]);
apply_landlock(rules)?;
exec(child_process)?;
```

**What each worker is allowed:**

| Worker | FS read | FS write | Network | exec |
|---|---|---|---|---|
| voice | /usr, /lib, models dir | ring, tmp | 127.0.0.1:11434 (Ollama) | python, piper, whisper |
| a11y | /usr, /lib | ring, tmp | none | python |
| cdp | /usr, /lib | ring, tmp | 127.0.0.1:9222–9300 | python |
| memory | /usr, /lib, DB | DB, WAL, ring | none | python |
| referee | /usr, /lib, Lean toolchain, anchor mount (RO) | /tmp/referee-* only | none | python, lake, lean |
| gamescope | /usr, /lib, app bundle | gamescope sock, /tmp | none | gamescope, app |

**Orchestrator itself runs unsandboxed** — it needs full filesystem and network access to mediate for workers. This is the trust assumption of §1.2: the orchestrator is the boundary; workers are untrusted.

**Referee is the strictest.** Read-only mount of the frozen anchor (`/etc/ultron/anchor`), no network, exec limited to Lean toolchain. Cannot modify the anchor by construction.

**Session keypair (see §2.7)** is held only in orchestrator memory. It is never written to disk and never enters any worker.

### §2.6 Memory Contradiction Resolution (NEW in v1.1)

The single-writer queue serializes writes. Within that serialization, the memory worker resolves contradictions using **four TOKI operators**. Each operator is selected by the intent's `edge_type` and applies in a fixed order.

**Operator selection table:**

| Incoming edge | Operator | Rule |
|---|---|---|
| `SUPPORTS` | **Augment** | Increment `confidence` by `1 - confidence` × 0.25. No state transition. |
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

**§2.6.3 Crypto-shred.** Every belief row may carry `crypto_key_id`. The key itself lives in the `keyring` table, encrypted by the OS keyring master (libsecret on Linux). On `ARCHIVED → PURGED`:

1. Delete the key from the OS keyring (unrecoverable).
2. Update `keyring.destroyed_ns = now`.
3. Update `beliefs.state = 'PURGED'`, `proposition = '<tombstone>'`, `crypto_key_id = NULL`.
4. Write a `PURGED` event to `events` with the belief's SHA-256 as `intent_hash` (auditable deletion).

A `PURGED` belief's content is cryptographically unrecoverable. Its deletion is auditable via the event.

**Write-skew impossibility.** The single-writer queue means only one transaction commits at a time. Two transactions that would produce write-skew are serialized. No operator can observe an inconsistent intermediate state.

### §2.7 Session Keypair Lifecycle (NEW in v1.1)

The orchestrator holds one Ed25519 keypair per **session** (one process lifetime).

**Creation.** On startup, before any worker spawns:

1. Read `ULTron_SESSION_KEY_SEED` env var (32 bytes hex). If absent, generate 32 bytes from `getrandom(2)`.
2. Derive the Ed25519 keypair via `ed25519-dalek::SigningKey::from_bytes`.
3. Print the public key (32 bytes base64) to stdout and to `~/.config/ultron/session.pub` (0644).

**Propagation.** Every worker receives `ULTRON_ORCH_PUBKEY` (base64 of the public key) as an env var at spawn. Workers use it to verify that an incoming `UltronToolCall` was signed by their orchestrator.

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
| **Workers** | `TelemetryEvent.WorkerStateChange` | `k` kills the worker (restart via supervisor); `p` pauses heartbeats. |
| **Cedar** | `TelemetryEvent.PolicyDecision` | `f` shows the full policy bundle; `e` exports the last 100 decisions as a test corpus. |

HUD is disabled by default; enabled with `ULTRON_HUD=1`. It is a debugging aid, not a control surface — every action in the HUD can also be done via CLI.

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

Orchestrator writes `UltronToolCall` to `a11y-down` or `cdp-down`. Worker calls `is_valid(lease)` immediately before effectuation, then:

- **T0:** spawns Slack with `--remote-debugging-port=9222` in Gamescope; returns CDP endpoint.
- **T4:** calls `a11y-computer-use.launch("slack")`; returns tree root.

Worker writes `TOOL_RESULT` to `a11y-up` with `outcome=ALLOWED` and `actual_post_state_hash`.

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
  string rationale = 5;
  string dag_node_id = 6;
  string parent_intent_id = 7;
}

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
| `ultron-ipc` | Tachyon bindings, frame codec, ring lifecycle |
| `ultron-supervisor` | Erlang-style supervisor, reaper, OOM guard, sandbox (§2.5) |
| `ultron-memory` | SQLite schema, single-writer queue, bitemporal queries, TOKI operators |
| `ultron-proto` | Protobuf definitions, deterministic serialization |

**Python package:** `ultron_workers.base` (per §4.6), `ultron_workers.echo`.

**Phase 1 gate criteria (all must pass before Phase 2):**

1. Text command on stdin → `echo.say` Intent → Cedar → Ed25519 → dispatch → echo worker → result, within **50 ms p99**.
2. Result committed to SQLite with monotonic `causal_seq`; `SELECT` on `events` returns full chain.
3. Killing echo worker mid-call → supervisor restarts within **200 ms**; DAG node marked `FAILED`; orchestrator survives.
4. `provenance=remote-content` + `action=file.write` → **DENIED** with `DENIAL_POLICY_REMOTE_CONTENT_WRITE`.
5. Stale nonce → **DENIED** with `DENIAL_PROOF_STALE_NONCE`.
6. Mismatched `pre_state_hash` → **DENIED** with `DENIAL_EFFECT_PRE_HASH_MISMATCH`.
7. Orchestrator survives 100 consecutive SIGKILLs of echo worker with no fd/zombie leak.
8. **NEW:** All worker subprocesses spawn inside Landlock; a worker attempting to write outside its allowlist receives `EACCES`.
9. **NEW:** Heartbeat timeout kills a `SIGSTOP`'d worker within `heartbeat_timeout_ms + term_grace_ms + 1s`.
10. **NEW:** Canonical serialization parity test (Rust vs. Python) passes on 1000 synthetic `UltronToolCall` variants.

### §5.2 Phase 2 — UI & Sub-OS Effectuation (Weeks 7–12)

| Component | Responsibility |
|---|---|
| `ultron_workers.a11y` | AT-SPI2 reader, provenance classifier (§4.7) |
| `ultron_workers.cdp` | `chromiumoxide` client for T0 |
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
8. **NEW:** `CURRENT` query never returns `ARCHIVED` or `PURGED`; `HISTORICAL` query returns them ordered by `tx_from`.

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

**Gate 1 — Property specification.**
The evolver must output a Lean 4 theorem alongside the code stating the safety property:

```lean
theorem worker_conforms_to_policy (input : WorkerInput) :
  let output := worker_run input
  Cedar.allows (effect_of output) → Policy.satisfied (effect_of output)
```

The theorem references `Cedar.allows` and `Policy.satisfied` from `lean/CedarModel.lean`, which must be a **formal model refinement** of the running Rust Cedar. The `policy_hash` in the Intent must match the model's policy version.

**Gate 2 — Proof generation.**
A separate prover LLM (or the same model in prover role) generates the Lean 4 proof term. Incomplete proofs are retried with the compiler's error messages as feedback (FANS/Delta Prover pattern). Max 5 iterations.

**Gate 3 — Mechanical verification.**
Lean 4 compiler type-checks the proof. A proof that does not type-check is rejected. Success requires a `lake build` with zero errors.

**Gate 4 — Statement faithfulness audit.**
The `hpflow`-style statement comparator checks for:
- **Vacuous premises** (theorem trivially true, e.g. `theorem t : True := trivial`).
- **Weakened postconditions** (theorem proves a weaker property than required).
- **Non-standard axioms** (e.g. `axiom cheat : False` — everything becomes provable).

The audit rejects if any of the three conditions is met. A passing proof of a wrong theorem is worse than no proof.

**After all four gates pass**, the code enters the execution sandbox for dynamic testing. The Lean proof is **necessary but not sufficient** — it guarantees conformance to the formal model, not to the running system. Faithfulness of the model is itself audited by:

- A **differential test** between `lean/CedarModel.lean` and the running Cedar binary over a 10,000-case corpus. Any divergence invalidates the proof gate.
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
6. Differential test between Lean Cedar model and running Cedar binary agrees on **100% of 10,000 cases**; divergence invalidates the proof gate.

### §5.5 Phase Dependency Graph

```
Phase 1 (Core Engine)
  ├── requires: Rust toolchain, Tachyon build deps, SQLite, Landlock (kernel ≥5.15)
  └── produces: working command loop, supervisor, memory schema, sandbox
        │
        ▼
Phase 2 (UI / Sub-OS)
  ├── requires: Phase 1
  ├── requires: a11y-computer-use, chromiumoxide, Gamescope, zwlr_virtual_pointer_v1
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
| **S1: Tachyon builds** | `pip install tachyon-ipc` + `cargo add tachyon-ipc`; 1M-frame round-trip both languages | Hand-written SPSC ring over `mmap` (~300 lines Rust, ~100 Python). Interface in §2.2 unchanged. |
| **S2: Canonical serialization parity** | Identical `UltronToolCall` in Rust and Python → `sha256` equal | Canonical JSON or length-prefixed; sign over that. Amend §4.1. |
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
│   ├── cdp.py
│   ├── memory.py
│   ├── echo.py
│   └── referee.py
├── proto/ultron/v1/tool_call.proto
├── policy/ultron-base.cedar
├── migrations/001_init.sql
├── lean/CedarModel.lean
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

**Spine-first task ordering.** Do not build bottom-up (all crates first). Build the thinnest vertical slice first:

```
001  Tachyon ring codec, Rust round-trip only              (spike)
002  Python ring reader, hardcoded frame                   (spike)
003  protobuf prost + python round-trip byte-equality      (spike — §6 S2)
004  SQLite migration + single insert + causal_seq
005  Cedar crate + one allow / one deny
006  ed25519-dalek sign + verify
007  **Spine:** stdin → Intent → Cedar → Ed25519 → ring →
     echo → ring → SQLite → stdout          (first real milestone)
008  tokio::process + ring handoff (§2.2)
009  Supervisor + gate_03
010  Landlock sandbox + gate_08
011  Nonce store + gate_05
012  Effect pre/post hash + gate_06
013  Provenance gate + gate_04
014  Reaper + OOM guard + gate_07
015  Heartbeat timeout + gate_09
016  Canonical serialization parity + gate_10
```

**Agent session protocol.** One task per session. Prompt template:

> Read `docs/BLUEPRINT.md` once, starting with §0. Read `TASKS/NNN_name.md`. Implement only that task. Run the acceptance command before declaring done. If ambiguous, stop and ask.

**Changelog discipline.** Any deviation from the blueprint is recorded in §7 with a reason and version bump.

---

## §6 Pre-Flight Spikes (Reference)

See §5.6. Run S1, S2, S3 before `TASKS/001`. All three must pass before the spine is built. If a spike fails, record the fallback and amend §7.

---

## §7 Changelog

| Version | Date | Change | Reason |
|---|---|---|---|
| 1.0 | — | Initial frozen blueprint | Research phase concluded |
| 1.1 | — | Added §1.5 (platform matrix, Linux-only v1.0); §2.5 (security & sandboxing); §2.6 (TOKI operators, γ-decay, crypto-shred); §2.7 (session keypair lifecycle); §2.8 (logging & telemetry); §2.9 (HUD panels); §3.7 (BALD/EFE math); §4.2 (denial reason taxonomy); §4.5 (intent vocabulary); §4.6 (worker base class); §4.7 (provenance classifier); §5.4.1–§5.4.3 (HSI three-scope, four gates, capability probe); §5.7 (implementation workflow). Amended §1.4 (added `EPISTEMIC_INVESTIGATION` provenance); §2.1 (added keypair-manager, telemetry-emitter tasks); §2.3 (heartbeat interval/timeout); §2.4 (schema: `decay_rate`, `keyring` table); §4.1 (added provenance value 5); §4.4 (lease TTL defaults); §5.1 (gate_08, gate_09, gate_10). | Audit revealed 19 gaps between prior rounds and v1.0. |

**Amendment procedure.** Human edits this file, appends a row to §7, increments the version. Agents never edit this file.

---

**End of Blueprint v1.1.**
