# Task 008 — `tokio::process` ring handoff

## Goal

Spawn the echo worker as a real child process, give it `ULTRON_RING_UP` / `ULTRON_RING_DOWN`,
wait for its `CONTROL{READY}` frame within `ready_timeout_ms`, and reap it correctly on exit.
The failure this task exists to prevent is subtle: a child that never becomes ready, a child
that is killed but not reaped, and a child that outlives the orchestrator because nobody set
`PR_SET_CHILD_SUBREAPER`.

## Authorized blueprint sections

- §2.2 (ring lifecycle steps 1–5, `ready_timeout_ms`)
- §2.3 (child spawning, `kill_on_drop`, reaper)
- §2.5 (subreaper requirement — C4)
- §5.6 S3
- §5.7 task 008

## Files

- `crates/ultron-supervisor/src/spawn.rs` (create)
- `crates/ultron-supervisor/src/subreaper.rs` (create — `PR_SET_CHILD_SUBREAPER`)
- `crates/ultron-supervisor/tests/handoff.rs` (create)
- `python/ultron_workers/base.py` (create — the §4.6 class, env reading + READY frame)

## Dependencies

- `tokio` (`process`, `signal`)
- `nix` (or `libc`) for `prctl(PR_SET_CHILD_SUBREAPER)`

## Acceptance

- `cargo test -p ultron-supervisor handoff` — 100 spawns, each child writes READY and exits
  cleanly; asserts 0 ready-timeouts, and after each join `/proc/<pid>` is gone (no zombie).
- Adversarial cases: a child that never writes READY is killed within `ready_timeout_ms` plus
  grace; a `SIGSTOP`'d child is detected by the reaper path rather than by luck.
- `bash tests/phase1/subreaper_check.sh` — a grandchild outliving its parent is reaped by the
  orchestrator, not reparented to init.
- Gate reference: **§5.6 S3** (100/100 handoffs, 0 timeouts, 0 zombies). Gate 3 (restart
  timing) belongs to task 009.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
