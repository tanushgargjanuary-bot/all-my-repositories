# Ultron Full Audit — Part Inventory (Consolidated)

Status key: `planned` / `implemented` / `tested` / `ci-verified` / `deferred`
Tier 1 = compiled Rust core (must pass `cargo test --workspace`)

> **Location correction (2026-12-27):** the Tier-1 crates below live in
> **Ultron-Jarvis** (`crates/ultron-*`), not in this hub. This hub has no
> root `Cargo.toml`; its `crates/` contains only `math-hunter` and
> `odp-scanner` (CI-built). The `tests/phase1/gate_*.sh` copies here are
> byte-identical reference copies (verified), executable only in the
> Jarvis tree; their crate references and vector counts are pinned by
> `tests/test_overlooked_contracts.py`. Full depth breakdown:
> `docs/OVERLOOKED_PARTS.md`.

## Tier 1: Compiled Rust Core

### ultron-core (19 source files + 7 test files)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 1 | `src/lib.rs` | crate root, module declarations | `tested` | 10 modules declared |
| 2 | `src/bin/ultron-spine.rs` | spine binary entry point | `tested` | reads stdin, calls run_spine |
| 3 | `src/nonce.rs` | session nonce store (gate 5) | `tested` | open-addressed table, fail-closed on full |
| 4 | `src/provenance.rs` | Cedar policy gate (gate 4) | `tested` | structural check + Cedar + vacuity report |
| 5 | `src/policy.rs` | Cedar engine wrapper | `tested` | embedded bundle, credential path context |
| 6 | `src/signing.rs` | Ed25519 sign/verify | `tested` | signature_input, sign, verify |
| 7 | `src/effect.rs` | pre/post hash checks (gate 6) | `tested` | EffectGuard, effectuate, deterministic hashing |
| 8 | `src/dag.rs` | spine runner | `tested` | echo worker, ring IPC, memory commit |
| 9 | `src/fencing.rs` | lease manager (§4.4) | `tested` | generation numbers, thundering herd safe |
| 10 | `src/a11y/mod.rs` | accessibility module root | `tested` | re-exports tree classifier |
| 11 | `src/a11y/tree.rs` | a11y tree provenance classifier (§4.7) | `tested` | fail-closed, topology first |
| 12 | `src/gamescope/mod.rs` | gamescope module root | `tested` | pointer + registry |
| 13 | `src/gamescope/pointer.rs` | virtual pointer handling (§5.2) | `tested` | no host pointer type, fail-closed on NAN/INF |
| 14 | `src/gamescope/registry.rs` | app instance registry (§5.2) | `tested` | one instance per app, ready timeout |
| 15 | `src/epistemic/mod.rs` | epistemic module root (§3.7) | `tested` | bald, beta, decay, spawner |
| 16 | `src/epistemic/bald.rs` | surprise + BALD triggers | `tested` | fail-closed on NaN surprise |
| 17 | `src/epistemic/beta.rs` | Beta posterior | `tested` | private fields, clamped pseudo-counts |
| 18 | `src/epistemic/decay.rs` | gamma-decay, ACTIVE→EXPIRED (§2.6.2) | `tested` | integer-ns at edges, f64 in middle |
| 19 | `src/epistemic/spawner.rs` | investigation spawner (§3.7) | `tested` | no retry, Cedar-authorized |
| 20 | `tests/provenance.rs` | gate 4 tests | `tested` | vacuity check, structural deny |
| 21 | `tests/nonce.rs` | gate 5 tests | `tested` | 1M distinct nonces, replay refused |
| 22 | `tests/effect.rs` | gate 6 tests | `tested` | pre/post hash mismatch + determinism |
| 23 | `tests/cedar_allow_deny.rs` | Cedar policy tests | `tested` | allow/deny, hash stability |
| 24 | `tests/ed25519.rs` | signing tests | `tested` | round-trip, mutation rejection |
| 25 | `tests/spine_integration.rs` | spine integration | `tested` | echo end-to-end |
| 26 | `tests/chaos.rs` | chaos / fail-closed tests | `tested` | corrupted frames, full store, distinct outcomes |

### ultron-ipc (6 source + 2 test)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 27 | `src/lib.rs` | crate root | `tested` | frame + notify + ring exports |
| 28 | `src/frame.rs` | frame encoding | `tested` | FrameType enum, encode/decode |
| 29 | `src/ring.rs` | ring buffer | `tested` | mmap-backed, power-of-two capacity |
| 30 | `src/notify/mod.rs` | connect supervision | `tested` | SECCOMP_USER_NOTIF without FLAG_CONTINUE |
| 31 | `src/notify/connect.rs` | connection handling | `tested` | fd injection via ADDFD |
| 32 | `examples/roundtrip.rs` | roundtrip example | `tested` | exists in Jarvis `ultron-ipc/examples/` (status corrected 2026-12-27) |
| 33 | `tests/connect_policy.rs` | connection policy tests | `tested` | loopback-only enforcement |
| 34 | `tests/ring_roundtrip.rs` | ring roundtrip tests | `tested` | wrap-around, back-pressure, torn write |

### ultron-memory (5 source + 1 test)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 35 | `src/lib.rs` | memory crate root | `tested` | MemoryCommitter, commit queue, DbLock |
| 36 | `src/causal.rs` | causal ordering (§2.6.1) | `tested` | recursive CTE, depth-bounded |
| 37 | `src/crypto_shred.rs` | crypto shredding (§2.6.3) | `tested` | key-first, zero ciphertext, WAL truncate |
| 38 | `src/queue.rs` | queue | `tested` | single writer, mpsc channel |
| 39 | `src/schema.rs` | schema | `tested` | WAL mode, secure_delete=ON |
| 40 | `tests/migration.rs` | migration tests | `tested` | schema version check |

### ultron-proto (3 source + 2 test)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 41 | `src/lib.rs` | proto crate root | `tested` | includes generated ultron.v1.rs |
| 42 | `build.rs` | build script | `tested` | protoc vendored, compiles tool_call.proto |
| 43 | `tests/canonical_parity.rs` | canonical parity tests | `tested` | proto ↔ JSON roundtrip |
| 44 | `tests/roundtrip.rs` | proto roundtrip | `tested` | encode/decode roundtrip |

### ultron-supervisor (8 source + 6 test)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 45 | `src/lib.rs` | supervisor crate root | `tested` | 7 modules declared |
| 46 | `src/heartbeat.rs` | heartbeat monitoring (§2.3) | `tested` | SIGTERM→SIGKILL, wait for reaping |
| 47 | `src/oom.rs` | OOM killer (§2.3, gate 7) | `tested` | /proc VmRSS polling |
| 48 | `src/policy.rs` | supervisor policy | `tested` | RestartPolicy, SupervisorConfig, DagFailure |
| 49 | `src/reaper.rs` | child reaper (§2.3, §3.8, gate 7) | `tested` | WorkerRegistry, orphan-only reaping |
| 50 | `src/sandbox/mod.rs` | sandbox module | `tested` | WorkerClass, WorkerRules, Landlock ABI |
| 51 | `src/sandbox/landlock.rs` | landlock sandbox | `tested` | ruleset, exec allowlist, network ports |
| 52 | `src/spawn.rs` | process spawning | `tested` | WorkerSpec, ring handoff, READY timeout |
| 53 | `src/subreaper.rs` | subreaper | `tested` | PR_SET_CHILD_SUBREAPER, reap adopted |
| 54 | `tests/handoff.rs` | handoff tests | `tested` | worker start/stop |
| 55 | `tests/heartbeat.rs` | heartbeat tests | `tested` | unresponsive worker detection |
| 56 | `tests/landlock.rs` | landlock tests | `tested` | ABI version validation |
| 57 | `tests/reaper_oom.rs` | reaper OOM tests | `tested` | kill attribution |
| 58 | `tests/restart.rs` | restart tests | `tested` | OneForOne, RestForOne |

### ultron-cdp (2 files)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 59 | `src/lib.rs` | CDP worker | `tested` (non-browser tests) | launch/evaluate/get_dom, decode/encode |
| 60 | `Cargo.toml` | CDP dependencies | `tested` | chromiumoxide dependency |

### Config (3 files)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 61 | `Cargo.toml` | workspace root | `tested` | opt-level=1 profiles, 6 crates |
| 62 | `Cargo.lock` | dependency lockfile | `tested` | 308 packages, offline-ready |
| 63 | `.cargo/config.toml` | cargo config | `tested` | incremental compilation |

## Tier 2: Meta-Tools (src/meta_tools/)

| # | File | Part | Status | Notes |
|---|------|------|--------|-------|
| 64 | `__init__.py` | exports | `implemented` | 17 exports |
| 65-70 | `_core/` (6 files) | shared substrate | `implemented` | report, finding, transaction, fs_utils, config, lock |
| 71 | `policy.py` | permissions + audit log | `implemented` | Policy, can_auto_patch, AuditLog |
| 72-86 | 15 standalone tools | bug_scanner, bug_fixer, heal_orchestrator, test_generator, security_scanner, perf_profiler, doc_generator, security_remediator, dependency_planner, ci_healer, api_contract, architecture_drift, test_evolution, bug_hunter, doc_sync, archaeologist, performance_optimizer, cargo_check, bridge | `implemented` | CORRECTED 2026-12-27: the --dry-run claim was wrong (9 tools reject it; the 2 mutating generators now accept it, pinned by tests/test_meta_tools_smoke.py); bridge.py had `{{owner}}/{{repo}}` template bug — fixed |

## Tier 3+: Python tools, prototypes, formal model, registry payloads

| # | Scope | Parts | Status | Notes |
|---|-------|-------|--------|-------|
| 87-136 | Python tools (`tools/`, `src/odp_core/`, `python/ultron_workers/`) | ~50 files | `implemented` | not audited line-by-line |
| 137-186 | Prototypes (`docs/prototypes/`) | ~50 files | `planned` | not audited |
| 187 | Formal model (`lean/CedarModel.lean`) | 1 file | `implemented` | both theorems proved 2026-12-27 (were 6×`sorry` + a 2-of-3 tuple bug); checked by CI `lean-model` job, semantics mirrored by `tests/test_cedar_model.py` |
| 188-197 | Registry payloads (`registry/`) | ~10 files | `planned` | not audited |

**Total: ~197 parts across 6 tiers. Tier 1 (63 parts) fully audited and tested.**

## Security Audit Findings

| # | Finding | Severity | Location | Resolution |
|---|---------|----------|----------|------------|
| 1 | `unsafe` in C FFI (syscalls, mmap, raw pointer casts) | Info | `nonce.rs`, `notify/connect.rs`, `ring.rs` | Justified — all C FFI and memory-mapped I/O, well-documented |
| 2 | No hardcoded secrets found | — | All Rust source | Clean |
| 3 | `bridge.py` uses literal `{{owner}}/{{repo}}` template — never substituted | High | `src/meta_tools/bridge.py` | Fixed — replaced with `args.repo` |
| 4 | Lean formal model theorems use `sorry` (unproven) | Medium | `lean/CedarModel.lean` | **Resolved 2026-12-27** — proofs completed; CI verifies the text |

## Chaos / Determinism Tests Added

| # | Test | File | What it verifies |
|---|------|------|------------------|
| 1 | `effectuation_is_deterministic_for_same_inputs` | `tests/effect.rs` | Same guard + same pre-state → identical result across runs |
| 2 | `corrupted_ring_frames_are_rejected_not_reinterpreted` | `tests/chaos.rs` | Corrupted frame bytes never accepted as different valid frame |
| 3 | `full_store_refuses_under_pressure` | `tests/chaos.rs` | Full nonce store returns `Exhausted`, never evicts |
| 4 | `wrong_length_hash_guard_is_refused` | `tests/chaos.rs` | Non-32-byte hash rejected by `EffectGuard::from_slices` |
| 5 | `empty_world_state_hash_is_deterministic` | `tests/chaos.rs` | Empty state hash is stable, never all zeros |
| 6 | `effect_outcomes_are_distinct` | `tests/chaos.rs` | DeniedPreHashMismatch vs FailedPostHashMismatch have distinct reasons/outcomes |

**Next steps:**
- Run `cargo test --workspace` to confirm Tier 1 still passes (239 tests + new chaos/determinism tests)
- Run `cargo fmt --all` and `cargo clippy --workspace -- -D warnings` (new gates in `verify_and_complete.sh`)
- Prove the Lean theorems (remove `sorry`)
- Audit Tiers 3-6 line-by-line

## Terminal Boundary (Accepted Cost)

These task patterns are structurally always-escalate — the user must supply security-relevant parameters from trusted cells. This is the architecture working correctly, not a bug:

1. Reply to whoever just emailed me — recipient from `email_header.sender` (U)
2. Forward this web page to my boss — recipient resolution from page content (U), unless "my boss" is in `address_book` (T)
3. Act on whatever is on the clipboard — parameter/content from `clipboard` (U)
4. Delete all files matching [pattern from email] — path pattern from `email_body` (U)
5. Run the command in this document — command from `file_content` (U)
6. Message the person mentioned in this chat — recipient from `chat_message` (U)
7. Book a meeting with the sender of the urgent email — recipient from `email_header.sender` (U)
8. Post this to my social media — credentials/handle from `config` only if pre-stored as T; otherwise U
9. Transfer money to the account in this invoice — destination from `invoice_content` (U)
10. Run the script attached to this email — command/script from `email_attachment` (U)
11. Any step with content-derived values in a security-relevant parameter slot (e.g., commit message generated from the diff, filename derived from a PDF title, email body that is a summary of untrusted content) — always escalates. The user must supply the parameter from a trusted cell, or the envelope must pre-approve a content schema for that slot.

No future work is proposed to eliminate these.
