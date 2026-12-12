# Task 015 — Heartbeat timeout (kill *and* reap)

## Goal

Declare a worker dead when its heartbeat stops — which catches the case a `SIGKILL` test
cannot, a worker blocked in a syscall while its parent waits forever — and then prove the
worker was **reaped**, not merely signalled. A stopped-then-killed child that nobody waits for
is a zombie, and a supervisor that leaves zombies is a supervisor that eventually cannot spawn.

## Authorized blueprint sections

- §2.3 (heartbeat interval 2 s, timeout 6 s, termination sequence)
- §4.2 (`FAILED_WORKER_UNRESPONSIVE`)
- §5.1 gate 9
- §5.7 task 015

## Files

- `crates/ultron-supervisor/src/heartbeat.rs` (create)
- `crates/ultron-supervisor/tests/heartbeat.rs` (create)
- `python/ultron_workers/base.py` (modify: the heartbeat write in `run()` only)
- `tests/phase1/gate_09.sh` (create)

## Dependencies

- `tokio` (`time`, `sync`)
- no new external crates

## Acceptance

- `bash tests/phase1/gate_09.sh` — `SIGSTOP` the worker; it is killed within
  `heartbeat_timeout_ms + term_grace_ms + 1s`, and then `ps -o stat= -p <pid>` returns **empty
  within 1 s**. A `Z` line is a failure, and a `Z` that persists past 1 s fails too (gate 9).
- `cargo test -p ultron-supervisor heartbeat` — heartbeats at 2 s keep a slow worker alive;
  a single missed window does not; two do. The restart policy applied matches §2.3.
- Gate reference: **§5.1 gate 9**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
