# Task 011 — Nonce store (session-scoped replay defence)

## Goal

Reject any `UltronToolCall` whose 16-byte nonce has been seen before in this session, and
reject every nonce from a previous session by construction (the store starts empty). The
design point is that a restart is a re-authorisation, not a resumption: after a crash, an old
signed call must be worthless.

## Authorized blueprint sections

- §2.7 (session-scoped nonces)
- §4.1 (`nonce` field, 16 bytes CSPRNG)
- §4.2 (`DENIAL_PROOF_STALE_NONCE`)
- §5.1 gate 5
- §5.7 task 011

## Files

- `crates/ultron-core/src/nonce.rs` (create)
- `crates/ultron-core/tests/nonce.rs` (create)
- `tests/phase1/gate_05.sh` (create)

## Dependencies

- `ring` or `getrandom` (CSPRNG for generation)
- `dashmap` only if the concurrency test shows contention; otherwise `std` + a shard

## Acceptance

- `bash tests/phase1/gate_05.sh` — replay a captured call: first accepted, second denied with
  `DENIAL_PROOF_STALE_NONCE` (gate 5). Then restart the orchestrator and replay the same call:
  denied again.
- `cargo test -p ultron-core nonce` — 1M distinct nonces admitted without collision; memory
  growth is bounded (a store that never evicts is a leak, and the test asserts the bound and
  the eviction policy documented in §2.7).
- Gate reference: **§5.1 gate 5**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
