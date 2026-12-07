# Task 009 — Supervisor restart (`one_for_one` / `rest_for_one`)

## Goal

Kill a worker mid-call and have the supervisor notice, restart it per policy, mark the DAG node
`FAILED`, and keep the orchestrator alive. Implement both restart strategies with their real
difference — `rest_for_one` restarts every child declared after the failed one, `one_for_one`
restarts only the failure — because a supervisor that restarts everything on any fault hides
ordering bugs until production.

## Authorized blueprint sections

- §2.3 (restart strategies, non-blocking semantics, kill latency bound)
- §2.5 (worker declaration order, as amended by v1.4.2 D9)
- §3.8 (DAG marked `FAILED` on worker failure)
- §5.1 gate 3
- §5.7 task 009

## Files

- `crates/ultron-supervisor/src/lib.rs` (create)
- `crates/ultron-supervisor/src/policy.rs` (create — one_for_one / rest_for_one)
- `crates/ultron-supervisor/tests/restart.rs` (create)
- `tests/phase1/gate_03.sh` (create)

## Dependencies

- `tokio` (`sync`, `time`)
- no new external crates

## Acceptance

- `bash tests/phase1/gate_03.sh` — kill the echo worker mid-call; asserts restart within
  **200 ms**, the DAG node is `FAILED` with `FAILED_WORKER_CRASH`, and the orchestrator's pid
  is unchanged afterwards (gate 3).
- `cargo test -p ultron-supervisor restart` — `one_for_one` leaves siblings untouched;
  `rest_for_one` restarts declared-after children only, in declaration order; a restart storm
  past `max_restarts` inside `window_seconds` stops the worker rather than looping.
- Declaration order (§2.5, as amended by v1.4.2 D9): **voice, memory, a11y, cdp, subos**.
  Because `rest_for_one` restarts every child declared after the failed one, killing `a11y`
  restarts `a11y`, `cdp` and `subos` and must leave `memory` running. That isolation is the
  property §5.2 gate 6 asserts; assert it here too.
- Gate reference: **§5.1 gate 3**.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
