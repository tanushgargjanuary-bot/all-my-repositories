> **Historical / superseded:** This task originally targeted a Rust workspace copied into the Hub. That 72-file copy has been removed. The canonical Rust implementation is now in [ULTRON](https://github.com/tanushgargjanuary-bot/ultron). This file is retained as a historical task record only; its Hub-relative source paths below are not current paths.
>
# Task 010 — Landlock sandbox + ABI probe

## Goal

Confine a worker with a Landlock ruleset — read allowlist, write allowlist, exec allowlist,
deny-by-default — and make the orchestrator refuse to start a networked worker when the kernel
cannot express what the ruleset asks for. The second half is the important one: on a kernel
below ABI 4 the network rights are **silently dropped**, so a sandbox that reports success
would be a sandbox with open network.

## Authorized blueprint sections

- §2.5 (ruleset shape, ABI probe and `SandboxError::LandlockTooOld`, worker allowlist table)
- §5.1 gates 8 and 11
- §5.7 task 010

## Files

- `crates/ultron-supervisor/src/sandbox/mod.rs` (create)
- `crates/ultron-supervisor/src/sandbox/landlock.rs` (create)
- `crates/ultron-supervisor/tests/landlock.rs` (create)
- `tests/phase1/gate_08.sh` (create)
- `tests/phase1/gate_11.sh` (create)

## Dependencies

- `landlock` crate (ABI-aware; must expose `abi_version()`)

## Acceptance

- `bash tests/phase1/gate_08.sh` — a worker writing outside its allowlist gets `EACCES`;
  a worker writing inside it succeeds. Both are real syscalls, not mocks.
- `bash tests/phase1/gate_11.sh` — with a stubbed `landlock_create_ruleset` reporting ABI 3,
  `spawn(voice)` returns `SandboxError::LandlockTooOld` and **no process is created**.
- `cargo test -p ultron-supervisor landlock` — ruleset construction for each worker class
  matches the §2.5 table (including `subos`: `/proc` read, `/environ` denied — C9).
- Gate references: **§5.1 gate 8**, **§5.1 gate 11**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
