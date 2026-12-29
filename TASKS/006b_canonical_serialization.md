# Task 006b — Canonical serialization parity (1000 variants)

## Goal

Generate 1000 `UltronToolCall` variants that together cover every presence combination the
signed format distinguishes, serialise each in Rust and in Python, and require all 1000
SHA-256 pairs to be identical. Any divergence is written to
`tests/phase1/canonical_divergence_{N}.txt` with both byte streams hex-encoded, because a
parity failure that is not reproducible is a parity failure that gets "fixed" by weakening the
test.

## Authorized blueprint sections

- §4.1 (canonical payload; `optional` presence on `rationale`, `dag_node_id`,
  `parent_intent_id` — explicit-absent and explicit-empty must differ)
- §5.1 gate 10
- §5.6 S2 (variant matrix, as restated)
- §5.7 task 006b

## Files

- `crates/ultron-proto/tests/canonical_parity.rs` (create — generator + hasher)
- `python/ultron_workers/tests/canonical_parity.py` (create — mirror generator)
- `tests/phase1/canonical_dump/{i}.bin` (create — 1000 files, gitignored if large)
- `tests/phase1/canonical_divergence_{N}.txt` (create only on failure)

## Dependencies

- test-only: `rand_chacha` (deterministic generator, fixed seed)
- no new Python dependency

## Acceptance

- `cargo test -p ultron-proto canonical_parity -- --nocapture` writes the Rust dump.
- `python3 -m pytest python/ultron_workers/tests/canonical_parity.py -q` writes and compares.
- Assertions: 1000/1000 equal; the matrix explicitly covers (1) absent vs empty vs value for
  each `optional string`, (2) message presence, (3) repeated counts 0/1/many, (4) `i64` edges
  `MIN`/`-1`/`0`/`1`/`MAX`, (5) `bytes` at 0/1/16. A skipped dimension fails the test, so the
  matrix cannot quietly shrink.
- Gate reference: **§5.1 gate 10**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
