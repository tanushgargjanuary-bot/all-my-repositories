# Task 002 — Python ring reader (hardcoded frame)

## Goal

Read the ring that task 001 produced from Python using only `mmap` + `memoryview`: open the
same file, validate the header (magic, capacity is a power of two, epoch matches), fill this
process's pid, and decode one hardcoded frame of a known type. The point is not features — it
is proving that two languages can share the segment with no copy and no serialization beyond
the length-prefixed frame, which is what §2.2 assumes for every worker.

## Authorized blueprint sections

- §2.2 (control segment fields, frame format, ring lifecycle steps 2–4)
- §4.6 (worker base class opens rings from env vars)
- §5.6 S1, S3
- §5.7 task 002

## Files

- `python/ultron_workers/ring.py` (create)
- `python/ultron_workers/tests/test_ring_reader.py` (create)
- `tests/phase1/ring_fixture.rs` (create — emits a fixed ring file for the Python test)

## Dependencies

- none (stdlib `mmap`, `memoryview`, `struct` only)

## Acceptance

- `cargo run -p ultron-ipc --example emit_fixture /dev/shm/ultron/test-ring`
- `python3 -m pytest python/ultron_workers/tests/test_ring_reader.py -q`
- Asserts: header parsed, pid written, the hardcoded `TOOL_RESULT` frame decoded to the
  expected fields, and a deliberately truncated frame is rejected rather than misread.
- Gate reference: **§5.6 S1** (cross-language half) and **S3** (pid handoff precondition).
  There is no standalone §5.1 gate for this task; it is a precondition for gates 1 and 3.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
