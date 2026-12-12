# Task 005 — Cedar crate, one allow and one deny

## Goal

Embed `policy/ultron-base.cedar`, evaluate it through the Cedar Rust crate, and get one
`ALLOW` and one `DENY` on the same request shape. The deny must come from a `forbid`, not from
the absence of a permit, so that forbid-first semantics are exercised rather than assumed. The
action names used here are the §4.5 `tool_name` values verbatim — decision D4 closed BL-1, and
`internal.*` names no longer exist anywhere.

## Authorized blueprint sections

- §4.3 (policy bundle, forbid-first semantics, `policy_hash`)
- §4.5 (the authoritative `tool_name` list)
- §5.1 gate 4 (the policy half of the provenance denial)
- §5.7 task 005

## Files

- `crates/ultron-core/src/policy.rs` (create)
- `crates/ultron-core/tests/cedar_allow_deny.rs` (create)
- `policy/ultron-base.cedar` (modify: rename the four legacy internal-prefixed action names
  to `echo.say` / `voice.transcribe` / `voice.speak` / `llm.summarize` per §4.3 as amended by
  D4; keep `when { resource.scheme == "internal" }` unchanged)

## Dependencies

- `cedar-policy` (pinned; the evaluation engine, not the Lean model)
- `sha2` (for `policy_hash`)

## Acceptance

- `cargo test -p ultron-core cedar_allow_deny`
  - `ALLOW`: `echo.say` on `internal://echo` with `resource.scheme == "internal"`.
  - `DENY`: `file.write` with `context.provenance == "remote-content"` — denied **by the
    forbid**, asserted by checking the decision diagnostics name the forbid, not "no permit".
  - `policy_hash` is stable across two loads of the same files and changes when one byte of
    the bundle changes.
- `policy/ultron-base.cedar` contains all four §4.5 action names (`echo.say`,
  `voice.transcribe`, `voice.speak`, `llm.summarize`) and no action name carrying the legacy
  internal prefix. The run-22 draft bundle currently has no internal-scheme permit at all, so
  the permit is added here, not merely renamed.
- Gate reference: this task has **no §5.1 gate of its own**. Its acceptance is the D4 action
  naming; the allow/deny evaluated here is the policy half that task 013 (gate 4) consumes
  end-to-end.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
