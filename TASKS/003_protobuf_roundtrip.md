# Task 003 — Protobuf byte-equality round-trip

## Goal

Generate Rust and Python types from `proto/ultron/v1/tool_call.proto` and prove that the same
logical `UltronToolCall` serialises to the same bytes on both sides. This is the prerequisite
for everything that signs: §4.1 hashes a canonical encoding of the call, so a single byte of
divergence between `prost` and `protobuf` turns every signature into a machine-specific value.

## Authorized blueprint sections

- §4.1 (`UltronToolCall`, canonical signature payload, `optional` presence note)
- §5.6 S2 (criterion)
- §5.7 task 003

## Files

- `crates/ultron-proto/build.rs` (create — `prost-build` codegen)
- `crates/ultron-proto/src/lib.rs` (create — re-exports)
- `crates/ultron-proto/tests/roundtrip.rs` (create)
- `python/ultron_workers/proto/__init__.py` (create — `protoc` output wrapper)
- `python/ultron_workers/tests/test_proto_roundtrip.py` (create)
- `tests/phase1/canonical_vectors/*.bin` (create — 4 fixed vectors, hex in a companion `.json`)

## Dependencies

- `prost` 0.12, `prost-build` 0.12 (build-dependency), `protoc-bin-vendored` (pinned compiler)
- Python: `protobuf>=4.25`

## Acceptance

- `cargo test -p ultron-proto roundtrip`
- `python3 -m pytest python/ultron_workers/tests/test_proto_roundtrip.py -q`
- Both suites read `tests/phase1/canonical_vectors/*.bin` and assert byte equality for all
  four, including one vector where `rationale` is **present but empty** (the D4/F2
  distinction from §4.1).
- Gate reference: **§5.6 S2**. The full 1000-variant matrix is task 006b, not this one.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
