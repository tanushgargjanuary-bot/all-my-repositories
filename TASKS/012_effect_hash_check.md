# Task 012 — Effect pre/post hash enforcement

## Goal

Compare the `EffectCommitment.pre_state_hash` against the world before acting, and the
`actual_post_state_hash` against the commitment after. A mismatch before the effect is a
denial; a mismatch after it is a recorded failure, because the effect already happened and
pretending otherwise would corrupt the audit trail.

## Authorized blueprint sections

- §4.1 (`EffectCommitment`)
- §4.2 (`DENIAL_EFFECT_PRE_HASH_MISMATCH`, `DENIAL_EFFECT_POST_HASH_MISMATCH`)
- §3.4 (lease/effect check at the effectuation boundary)
- §5.1 gate 6
- §5.7 task 012

## Files

- `crates/ultron-core/src/effect.rs` (create)
- `crates/ultron-core/tests/effect.rs` (create)
- `tests/phase1/gate_06.sh` (create)

## Dependencies

- `sha2`
- no new external crates beyond task 006's set

## Acceptance

- `bash tests/phase1/gate_06.sh` — a call whose `pre_state_hash` does not match reality is
  denied with `DENIAL_EFFECT_PRE_HASH_MISMATCH` and **no effect occurs** (gate 6). The mirror
  case: a post-hash mismatch is recorded as `FAILED_WORKER` with the actual hash stored, and
  the DAG node is failed rather than retried blindly.
- `cargo test -p ultron-core effect` — hash computation is stable across runs for the same
  state; both mismatch directions produce their own denial reason, never a generic error.
- Gate reference: **§5.1 gate 6**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
