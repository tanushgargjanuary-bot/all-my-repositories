# Task 007 — The spine: stdin → Intent → Cedar → Ed25519 → ring → echo → ring → SQLite → stdout

## Goal

The first real milestone: read a line from stdin, build an `echo.say` Intent, evaluate policy,
sign and verify the proof, hand the call to the echo worker over the ring, take the result
back, commit it to SQLite, and print it. Everything up to this point has been a part; this is
the first time they are one program. If it works, the architecture is real; if it takes 300 ms,
the 50 ms budget is already lost and better to know now.

## Authorized blueprint sections

- §3.1–§3.6 (the tick, in the echo-only form)
- §4.5 (`echo.say` is the only tool in scope)
- §4.6 (worker base class `run()` loop)
- §5.1 gate 1
- §5.7 task 007

## Files

- `crates/ultron-core/src/dag.rs` (create — single-node DAG, no scheduler yet)
- `crates/ultron-core/src/lib.rs` (modify: export `dag`, wire the spine entry point)
- `crates/ultron-core/src/bin/ultron-spine.rs` (create)
- `python/ultron_workers/echo.py` (create)
- `tests/phase1/gate_01.sh` (create — 200 iterations, p99 asserted)

## Dependencies

- `tokio` (rt-multi-thread, macros)
- `tracing`, `tracing-subscriber` (JSON layer per §2.8)

## Acceptance

- `bash tests/phase1/gate_01.sh` — 200 invocations of
  `echo "hello" | target/release/ultron-spine`, asserts every run exits 0 with the echoed
  text, and that **p99 end-to-end ≤ 50 ms** (gate 1). It also asserts one row in `events`
  per run with a strictly increasing `causal_seq`.
- `cargo test -p ultron-core spine_smoke` — the in-process form of the same path.
- Gate reference: **§5.1 gate 1**. Gate 2's schema half is task 004; this task only produces
  the rows gate 2 reads.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
