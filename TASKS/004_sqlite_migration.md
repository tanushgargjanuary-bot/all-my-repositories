# Task 004 — SQLite migration, one insert, causal_seq

## Goal

Apply `migrations/001_init.sql` to a fresh database, insert one event and one belief through
the memory worker's single write path, and confirm the schema's constraints are the ones the
blueprint claims. This task is where B1 (per-version uniqueness), B2 (nullable `dag_node_id`
tied to `VOICE_TRANSCRIPT`), B6 (`proposition_ciphertext`, `crypto_key_id NOT NULL`) and P10
(monotonic but gappy `causal_seq`) stop being prose and become enforced bytes on disk.

## Authorized blueprint sections

- §2.4 (schema, controlled vocabularies, single-writer invariant, pragmas)
- §2.6.3 (purge prerequisites: key acquired before the queue opens — C6)
- §3.6 (memory commit)
- §5.1 gates 2 and 15 (gate 2 as a precondition only)
- §5.7 task 004

## Files

- `crates/ultron-memory/src/lib.rs` (create)
- `crates/ultron-memory/src/schema.rs` (create — embedded migration, applied once)
- `crates/ultron-memory/src/queue.rs` (create — bounded channel, batch of ≤64)
- `crates/ultron-memory/tests/migration.rs` (create)
- `tests/phase1/gate_02.sh` (create — monotonicity, not contiguity)
- `tests/phase1/gate_15.sh` (create — crypto-shred schema shape)

## Dependencies

- `rusqlite` (bundled feature so the SQLite version is pinned by the build)
- `tokio` (mpsc for the committer)

## Acceptance

- `cargo test -p ultron-memory migration` — DDL applies, constraints reject what §2.4 says
  they reject (second ACTIVE row; `VOICE_TRANSCRIPT` with a node id; `ALLOWED` without one).
- `bash tests/phase1/gate_02.sh` — for consecutive commits `b > a`; a rolled-back batch leaves
  a gap and the gate still passes. (Script ships here; gate 2 is credited to task 007.)
- `bash tests/phase1/gate_15.sh` — `keyring` columns, `beliefs.crypto_key_id`,
  `state` CHECK admitting `PURGED`, `proposition_ciphertext` `BLOB NOT NULL`.
- Gate reference: **§5.1 gate 15**. Gate 2 (result → SQLite) is executed by task 007's runs
  and reads the schema built here; the monotonicity assertion above is this task's precondition
  for it, not a second claim on gate 2.
- Note: with libsecret unavailable the worker must exit once with `E_KEYRING_UNAVAILABLE`
  and not restart-loop (§2.6.3 C6). Asserted in `migration.rs`. **Gate attribution for this
  behaviour is open — see `docs/AUDIT.v1.4.1.blockers.md` BL-5.**

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
