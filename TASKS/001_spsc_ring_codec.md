# Task 001 — SPSC ring codec (Rust round-trip only)

## Goal

Build `ultron-ipc`'s single-producer/single-consumer ring exactly as §2.2 lays it out: a 4 KiB
control segment (head, tail, capacity, producer/consumer pid, epoch) plus an N MiB data
segment of `[u32 length][u8 type][payload]` frames, with every access acquiring/ releasing
pairs and no allocation after construction. Round-trip one million frames through it in Rust
alone. This is the first spike because every later task writes through this ring; if the
memory layout or the frame codec is wrong, everything above it is wrong.

## Authorized blueprint sections

- §2.2 (ring layout, frame types, lifecycle)
- §5.1 (`ultron-ipc` crate row)
- §5.6 S1 (what the spike must prove)
- §5.7 task 001

## Files

- `crates/ultron-ipc/Cargo.toml` (create)
- `crates/ultron-ipc/src/lib.rs` (create)
- `crates/ultron-ipc/src/ring.rs` (create)
- `crates/ultron-ipc/src/frame.rs` (create)
- `crates/ultron-ipc/tests/ring_roundtrip.rs` (create)

## Dependencies

- `libc` (mmap constants)
- `memmap2` (if a safe wrapper is preferred over raw `mmap`)
- dev-only: `criterion` (optional; the criterion is a single measured command, not a bench)

## Acceptance

- `cargo test -p ultron-ipc` — frame encode/decode round-trip, wrap-around at the segment
  boundary, full-buffer back-pressure, torn-write detection.
- `cargo run -p ultron-ipc --release --example roundtrip 1000000` prints drops, sustained
  frames/s and p99 ns/frame.
- Gate reference: **§5.6 S1** — 0 drops, ≥ 1M frames/s sustained, p99 < 500 ns/frame. No
  §5.1 gate depends on this task yet; S1 is its gate.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
