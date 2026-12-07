//! Effect pre/post hash tests (task 012, gate 6).
//!
//! The task's acceptance has three parts, and the third is the one that is usually missed:
//!
//! 1. a `pre_state_hash` mismatch is denied with `DENIAL_EFFECT_PRE_HASH_MISMATCH` **and no
//!    effect occurs** — asserted by counting effect invocations, not by inspecting the result;
//! 2. a post-hash mismatch becomes `FAILED_WORKER` with the **actual** hash stored, and the
//!    DAG node is failed rather than retried;
//! 3. both directions produce their **own** denial reason, never a generic error.

use std::sync::atomic::{AtomicUsize, Ordering};
use ultron_core::effect::{
    effectuate, hash_from_slice, post_check, pre_check, EffectGuard, EffectOutcome, PostCheck,
    PreCheck, WorldState, STATE_HASH_LEN,
};

fn world(app: &str) -> WorldState {
    WorldState::new()
        .set("app.state", app)
        .set("cdp.port", "9222")
        // A byte field containing the separator and a NUL, to make sure the encoding is
        // length-driven rather than delimiter-driven.
        .set("label", vec![0x00, 0x01, 0x00, 0xff])
}

#[test]
fn the_same_state_hashes_identically_across_runs_and_processes() {
    // gate 6's stability requirement. The assertion is on a literal digest so that a
    // change to the encoding is a deliberate act: if this fails, every stored
    // actual_post_state_hash in the database stops comparing equal, which is a migration
    // and not a test fix.
    let hash = world("running").hash();
    assert_eq!(
        hex(&hash),
        "97c940e9846339f9da4850c1c876b6d909c34e186ada0cac098fa184afb5693f",
        "the canonical encoding changed; this invalidates every recorded hash"
    );
}

#[test]
fn hashing_is_stable_for_the_same_state() {
    // "hash computation is stable across runs for the same state" — 1000 re-derivations,
    // because a HashMap-backed implementation would pass this by luck on a small key set
    // and fail under a different allocation pattern.
    let first = world("running").hash();
    for _ in 0..1000 {
        assert_eq!(world("running").hash(), first);
    }
}

#[test]
fn a_pre_hash_mismatch_denies_and_the_effect_never_runs() {
    // gate 6, first half. The counter is the assertion: a result claiming denial while
    // the closure ran would otherwise look correct.
    let calls = AtomicUsize::new(0);
    let committed_pre = world("running").hash();
    let committed_post = world("stopped").hash();
    let guard = EffectGuard::new(committed_pre, committed_post);

    let result = effectuate(&guard, &world("already_stopped"), || {
        calls.fetch_add(1, Ordering::SeqCst);
        world("stopped")
    });

    assert_eq!(result.outcome, EffectOutcome::DeniedPreHashMismatch);
    assert_eq!(
        calls.load(Ordering::SeqCst),
        0,
        "the effect closure ran despite a pre-hash denial"
    );
    assert_eq!(
        result.outcome.denial_reason(),
        Some("DENIAL_EFFECT_PRE_HASH_MISMATCH")
    );
    assert_eq!(result.outcome.events_outcome(), "DENIED_EFFECT_MISMATCH");
    assert_eq!(
        result.actual_post, None,
        "there is no post-state because nothing happened"
    );
    // The observed pre-hash must be recorded so the denial is debuggable.
    assert_eq!(result.actual_pre, world("already_stopped").hash());
    assert_ne!(result.actual_pre, result.committed_pre);
}

#[test]
fn a_post_hash_mismatch_is_recorded_as_failed_worker_with_the_actual_hash() {
    // gate 6, mirror case.
    let guard = EffectGuard::new(world("running").hash(), world("stopped").hash());

    let result = effectuate(&guard, &world("running"), || world("crashed_partway"));

    assert_eq!(result.outcome, EffectOutcome::FailedPostHashMismatch);
    assert_eq!(result.outcome.events_outcome(), "FAILED_WORKER");
    assert_eq!(
        result.outcome.denial_reason(),
        Some("DENIAL_EFFECT_POST_HASH_MISMATCH")
    );
    assert_eq!(
        result.actual_post,
        Some(world("crashed_partway").hash()),
        "the ACTUAL hash must be stored, not the committed one"
    );
    assert_ne!(result.actual_post, Some(result.committed_post));
    // "the DAG node is failed rather than retried blindly".
    assert!(!result.is_retryable());
}

#[test]
fn the_two_mismatch_directions_have_distinct_reasons() {
    // "both mismatch directions produce their own denial reason, never a generic error".
    let guard = EffectGuard::new(world("running").hash(), world("stopped").hash());

    let pre = effectuate(&guard, &world("nope"), || world("stopped"));
    let post = effectuate(&guard, &world("running"), || world("nope"));

    assert_ne!(pre.outcome.denial_reason(), post.outcome.denial_reason());
    assert_ne!(pre.outcome.events_outcome(), post.outcome.events_outcome());
    // And they are distinguishable from success.
    assert!(pre.outcome.denial_reason().is_some());
    assert!(post.outcome.denial_reason().is_some());
    assert_eq!(EffectOutcome::Allowed.denial_reason(), None);
}

#[test]
fn a_successful_effect_reports_the_observed_state_as_the_post_hash() {
    let guard = EffectGuard::new(world("running").hash(), world("stopped").hash());
    let result = effectuate(&guard, &world("running"), || world("stopped"));

    assert_eq!(result.outcome, EffectOutcome::Allowed);
    assert_eq!(result.outcome.events_outcome(), "ALLOWED");
    assert_eq!(result.actual_post, Some(result.committed_post));
    assert!(!result.is_retryable(), "a successful node must not be retried");
}

#[test]
fn the_guard_cannot_be_built_from_a_wrong_length_hash() {
    // A 20-byte "SHA-256" did not fail to match; it was never a hash. Comparing truncated
    // bytes would let a caller pass a truncated commitment and have it silently accepted
    // against a full-length observation.
    assert!(hash_from_slice(&[0u8; 20]).is_none());
    assert!(hash_from_slice(&[0u8; STATE_HASH_LEN]).is_some());
    assert!(EffectGuard::from_slices(&[0u8; 20], &[0u8; 32]).is_none());
    assert!(EffectGuard::from_slices(&[0u8; 32], &[]).is_none());
}

#[test]
fn effectuation_is_deterministic_for_same_inputs() {
    // gate 6 stability: same guard, same pre-state, same effect closure → identical result.
    // This must hold across runs; a non-deterministic hash would break every stored
    // actual_post_state_hash comparison in the database.
    let guard = EffectGuard::new(world("running").hash(), world("stopped").hash());

    let result1 = effectuate(&guard, &world("running"), || world("stopped"));
    let result2 = effectuate(&guard, &world("running"), || world("stopped"));

    assert_eq!(result1.outcome, result2.outcome);
    assert_eq!(result1.actual_post, result2.actual_post);
    assert_eq!(result1.committed_pre, result2.committed_pre);
    assert_eq!(result1.committed_post, result2.committed_post);
    assert_eq!(result1.is_retryable(), result2.is_retryable());
}

#[test]
fn the_pre_and_post_checks_are_not_interchangeable() {
    // The easiest mistake in this area: comparing the pre-hash against post reality. If
    // the two were interchangeable this test would pass by accident.
    let pre_hash = world("running").hash();
    let post_hash = world("stopped").hash();

    assert!(matches!(
        pre_check(&pre_hash, &world("running")),
        PreCheck::Proceed { .. }
    ));
    assert!(matches!(
        pre_check(&post_hash, &world("running")),
        PreCheck::Deny { .. }
    ));
    assert!(matches!(
        post_check(&post_hash, &world("stopped")),
        PostCheck::Matched { .. }
    ));
    assert!(matches!(
        post_check(&pre_hash, &world("stopped")),
        PostCheck::Mismatched { .. }
    ));
}

#[test]
fn canonical_bytes_are_unambiguous_under_boundary_shifting() {
    // ("ab","c") against ("a","bc"): with naive concatenation these collide.
    let left = WorldState::new().set("ab", "c");
    let right = WorldState::new().set("a", "bc");
    assert_ne!(left.hash(), right.hash());
    assert_ne!(left.canonical_bytes(), right.canonical_bytes());

    // An empty value must differ from an absent field.
    let empty_value = WorldState::new().set("a", "");
    let absent = WorldState::new();
    assert_ne!(empty_value.hash(), absent.hash());
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}
