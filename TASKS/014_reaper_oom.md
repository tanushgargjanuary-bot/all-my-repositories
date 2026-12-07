# Task 014 — Reaper and OOM guard

## Goal

Survive 100 consecutive `SIGKILL`s of the echo worker without leaking a file descriptor, a
zombie, or a thread, and kill a worker that exceeds its RSS budget. The reaper and the OOM
guard are the two mechanisms that decide whether the orchestrator is still alive after a long
day; both are testable without any security component in the way.

## Authorized blueprint sections

- §2.3 (reaper interval, OOM guard, `VmRSS` check, thresholds per worker)
- §3.8 (orchestrator survives worker death)
- §5.1 gate 7
- §5.7 task 014

## Files

- `crates/ultron-supervisor/src/reaper.rs` (create)
- `crates/ultron-supervisor/src/oom.rs` (create)
- `crates/ultron-supervisor/tests/reaper_oom.rs` (create)
- `tests/phase1/gate_07.sh` (create)

## Dependencies

- `tokio` (`time`, `sync`)
- `procfs` or direct `/proc/<pid>/status` parsing (no new dependency if hand-rolled)

## Acceptance

- `bash tests/phase1/gate_07.sh` — 100 `SIGKILL`s of the echo worker; after each, the worker
  is restarted and the orchestrator's fd count (`/proc/<pid>/fd`) and child count return to
  baseline. No zombies at the end (`ps -o stat=` for the orchestrator's children) (gate 7).
- `cargo test -p ultron-supervisor reaper_oom` — a worker that allocates past
  `oom_threshold_mb` is killed within one `oom_check_interval_ms` window and the kill is
  attributed to `FAILED_WORKER_OOM`, not to a generic crash.
- Gate reference: **§5.1 gate 7**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
