# Task 013 — Provenance gate (`remote-content` cannot write)

## Goal

Carry provenance from the Intent into the policy context and refuse the dangerous
combination end-to-end: `provenance=remote-content` with `action=file.write` must be denied
with `DENIAL_POLICY_REMOTE_CONTENT_WRITE`, and the denial must be visible in the committed
event rather than only in a log line. This is the single most load-bearing security property
in Phase 1, which is why it has its own task rather than a case in a larger one.

## Authorized blueprint sections

- §4.1 (`Provenance` enum, including `EPISTEMIC_INVESTIGATION`)
- §4.3 (the remote-content forbid; forbid-first semantics)
- §4.5 (`file.write` in the vocabulary)
- §5.1 gate 4
- §5.7 task 013

## Files

- `crates/ultron-core/src/provenance.rs` (create)
- `crates/ultron-core/tests/provenance.rs` (create)
- `tests/phase1/gate_04.sh` (create)

## Dependencies

- `cedar-policy` (already added in task 005)

## Acceptance

- `bash tests/phase1/gate_04.sh` — `provenance=remote-content` + `file.write` is denied with
  `DENIAL_POLICY_REMOTE_CONTENT_WRITE`, the `events` row records the denial, and no file is
  written (gate 4).
- `cargo test -p ultron-core provenance` — the same request with
  `provenance=user-typed` for a path under `/home/` is allowed, so the gate is not passing by
  denying everything; `EPISTEMIC_INVESTIGATION` on `file.read` is allowed and on `.ssh` is
  denied.
- Gate reference: **§5.1 gate 4**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
