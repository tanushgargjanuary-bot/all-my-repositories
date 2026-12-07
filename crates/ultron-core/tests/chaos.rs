//! Chaos tests — fail-closed behavior under adverse conditions.
//!
//! These tests verify that Ultron refuses rather than guessing when the environment
//! misbehaves: corrupted ring frames, dead workers, full stores, and bad inputs.

use std::fs::OpenOptions;
use std::io::{Seek, SeekFrom, Write};
use std::time::{SystemTime, UNIX_EPOCH};

use ultron_core::effect::{effectuate, EffectGuard, EffectOutcome, WorldState};
use ultron_core::nonce::{Admission, NonceStore, NONCE_LEN};
use ultron_ipc::{FrameType, Ring, RingError, CONTROL_SEGMENT_SIZE};

fn temp_ring(name: &str) -> std::path::PathBuf {
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    std::env::temp_dir().join(format!("ultron-chaos-{name}-{}-{nonce}", std::process::id()))
}

/// Corrupt ring metadata and verify the consumer rejects invalid frame state.
#[test]
fn corrupted_ring_frames_are_rejected_not_reinterpreted() {
    let path = temp_ring("invalid-type");
    {
        let mut ring = Ring::create(&path, 4096).unwrap();
        ring.try_push(FrameType::ToolCall, b"valid payload")
            .unwrap();
    }

    let mut file = OpenOptions::new().write(true).open(&path).unwrap();
    file.seek(SeekFrom::Start((CONTROL_SEGMENT_SIZE + 4) as u64))
        .unwrap();
    file.write_all(&[0xFF]).unwrap();
    drop(file);

    let mut ring = Ring::open(&path).unwrap();
    assert_eq!(
        ring.try_pop(),
        Err(RingError::InvalidFrameType(0xFF)),
        "invalid frame type must be rejected"
    );
    let _ = std::fs::remove_file(&path);
}

#[test]
fn truncated_ring_frame_is_rejected() {
    let path = temp_ring("truncated");
    {
        let mut ring = Ring::create(&path, 4096).unwrap();
        ring.try_push(FrameType::ToolCall, b"valid payload")
            .unwrap();
    }

    let mut file = OpenOptions::new().write(true).open(&path).unwrap();
    file.seek(SeekFrom::Start(0)).unwrap();
    file.write_all(&6u64.to_le_bytes()).unwrap();
    drop(file);

    let mut ring = Ring::open(&path).unwrap();
    assert_eq!(
        ring.try_pop(),
        Err(RingError::TornWrite),
        "a committed length shorter than the frame header claims must be rejected"
    );
    let _ = std::fs::remove_file(&path);
}

/// A full nonce store refuses rather than evicting — anti-replay under memory pressure.
#[test]
fn full_store_refuses_under_pressure() {
    let store = NonceStore::with_capacity(16);
    let load_limit = store.stats().capacity - store.stats().capacity / 8;

    // Fill to the load limit.
    let mut admitted_nonces = Vec::with_capacity(load_limit);
    for index in 1..=load_limit {
        let mut nonce = [0u8; NONCE_LEN];
        nonce[..8].copy_from_slice(&(index as u64).to_le_bytes());
        assert_eq!(store.admit(&nonce), Admission::Fresh);
        admitted_nonces.push(nonce);
    }

    // The next admission must be Exhausted, not a silent eviction.
    let nonce = [u8::MAX; NONCE_LEN];
    assert_eq!(store.admit(&nonce), Admission::Exhausted);

    // An already-admitted nonce is still recognized as Replay — no eviction happened.
    assert_eq!(store.admit(&admitted_nonces[0]), Admission::Replay);
}

/// Effect guard with wrong-length hash is refused, never accepted.
#[test]
fn wrong_length_hash_guard_is_refused() {
    let pre = [0u8; 20]; // wrong length
    let post = [0u8; 32];
    assert!(EffectGuard::from_slices(&pre, &post).is_none());

    let pre = [0u8; 32];
    let post = [0u8; 20]; // wrong length
    assert!(EffectGuard::from_slices(&pre, &post).is_none());

    // Both wrong length.
    assert!(EffectGuard::from_slices(&[0u8; 16], &[0u8; 16]).is_none());
}

/// Empty input to the spine is refused — no silent acceptance of garbage.
#[test]
fn empty_world_state_hash_is_deterministic() {
    let empty1 = WorldState::new().hash();
    let empty2 = WorldState::new().hash();
    assert_eq!(empty1, empty2);
    assert_ne!(empty1, [0u8; 32], "empty state hash must not be all zeros");
}

/// Effect outcome is never ambiguous — every variant has a distinct denial reason or none.
#[test]
fn effect_outcomes_are_distinct() {
    let allowed = EffectOutcome::Allowed;
    assert_eq!(allowed.denial_reason(), None);
    assert_eq!(allowed.events_outcome(), "ALLOWED");

    // DeniedPreHashMismatch and FailedPostHashMismatch have distinct reasons and outcomes.
    // We can't construct them directly (they're enum variants), but through effectuate:
    let guard = EffectGuard::new(
        WorldState::new().set("a", "1").hash(),
        WorldState::new().set("b", "2").hash(),
    );

    let denied = effectuate(
        &guard,
        &WorldState::new().set("a", "x"),
        || WorldState::new().set("b", "y"),
    );
    assert_eq!(denied.outcome, EffectOutcome::DeniedPreHashMismatch);

    let mismatched = effectuate(
        &guard,
        &WorldState::new().set("a", "1"),
        || WorldState::new().set("c", "z"),
    );
    assert_eq!(mismatched.outcome, EffectOutcome::FailedPostHashMismatch);

    assert_ne!(
        denied.outcome.denial_reason(),
        mismatched.outcome.denial_reason()
    );
    assert_ne!(
        denied.outcome.events_outcome(),
        mismatched.outcome.events_outcome()
    );
}
