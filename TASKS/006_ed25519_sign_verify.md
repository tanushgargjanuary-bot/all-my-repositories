# Task 006 — Ed25519 sign and verify

## Goal

Derive a session keypair from a 32-byte seed, sign the §4.1 canonical payload, and verify it —
including the three ways verification must fail: wrong key, mutated nonce, mutated timestamp.
This task owns the `signature_input` construction (the `0x00` separators and the big-endian
timestamp), because a plausible-looking but differently-framed hash produces signatures that
verify locally and nowhere else.

## Authorized blueprint sections

- §2.7 (seed source, zeroize, public key only to children)
- §4.1 (canonical signature payload, exactly)
- §5.1 gates 5 and 6 (both depend on a signature that verifies or refuses correctly)
- §5.7 task 006

## Files

- `crates/ultron-core/src/signing.rs` (create)
- `crates/ultron-core/tests/ed25519.rs` (create)

## Dependencies

- `ed25519-dalek` 2.x
- `zeroize` (seed buffer must not survive derivation)
- `sha2`

## Acceptance

- `cargo test -p ultron-core ed25519`
  - round-trip: sign then verify succeeds;
  - wrong public key → `DENIAL_PROOF_BAD_SIGNATURE`;
  - one flipped byte in `nonce`, in `timestamp_ns`, and in `intent.serialize()` each → reject;
  - the seed is zeroized: a test that reads the buffer after derivation sees only `0x00`.
- Known-answer test against a fixed seed → fixed signature, so a future refactor cannot
  silently change the framing.
- Gate reference: **§5.1 gate 5** (a stale nonce must be *rejected*, which requires a correct
  signature path first). Gate 6 (effect pre/post hash) is built on this framing but is owned
  by task 012.

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file
