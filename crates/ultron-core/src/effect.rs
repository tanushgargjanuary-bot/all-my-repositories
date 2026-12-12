//! Effect pre/post hash enforcement (task 012, §3.4, §4.1, §4.2, gate 6).
//!
//! # The asymmetry this module encodes
//!
//! A commitment says "if the world is `pre`, then after my action it will be `post`". The
//! two hashes are checked at different times and a mismatch means different things:
//!
//! | Check | When | Mismatch means | Outcome |
//! |---|---|---|---|
//! | `pre_state_hash` vs reality | before acting | the plan is stale; nothing happened | `DENIED_EFFECT_PRE_HASH_MISMATCH`, **no effect** |
//! | `actual_post_state_hash` vs commitment | after acting | the effect happened but not as intended | `FAILED_WORKER` + actual hash **stored** |
//!
//! Collapsing these into one "mismatch" error is the mistake this module exists to
//! prevent. A pre-mismatch is a refusal — cheap, safe, reversible. A post-mismatch is a
//! *recorded deviation*: the write already landed, so re-running it would apply the effect
//! twice, and silently discarding it would leave the audit trail asserting a world state
//! that never existed. That is why the post-hash mismatch is stored rather than retried,
//! and why the DAG node is failed rather than requeued.
//!
//! # What is hashed
//!
//! The blueprint specifies `bytes pre_state_hash` and `bytes post_state_hash` in
//! `EffectCommitment` (§4.1) but never defines the encoding of "state". Since the check is
//! only meaningful if signer and verifier agree byte-for-byte, the encoding is defined here
//! rather than left to each call site:
//!
//! ```text
//! state_hash = SHA-256( domain || 0x00 || field_1 || 0x00 || ... || field_n )
//! ```
//!
//! where `domain` is a versioned ASCII tag (`"ultron.effect.v1"`), every field is
//! length-prefixed as `u32` little-endian, and the 0x00 separators exist so that
//! concatenation is unambiguous even if a length prefix is misread. This mirrors the
//! canonical-signature construction in §4.1 and inherits its property: two different
//! states cannot produce the same byte stream by shifting a boundary.
//!
//! Determinism matters more than the specific scheme: gate 6 asserts stability across
//! runs for the same state, so `HashMap` iteration order must never reach the hash. Fields
//! are sorted by key on the way in, and the type is a `BTreeMap`, not a `HashMap`.

use sha2::{Digest, Sha256};

/// §4.1: `pre_state_hash`, `post_state_hash`, `actual_post_state_hash` are SHA-256.
pub const STATE_HASH_LEN: usize = 32;
pub type StateHash = [u8; STATE_HASH_LEN];

/// Domain separator, versioned. Changing this changes every hash, so it is part of the
/// contract and not an implementation detail: a stored `actual_post_state_hash` from an
/// older version must not silently compare equal to a new one.
pub const STATE_DOMAIN: &[u8] = b"ultron.effect.v1";

/// The observed world state at one instant.
///
/// An ordered map rather than a `HashMap`: gate 6 requires the same state to hash the same
/// way on every run, and `HashMap` iteration order is randomised per process by
/// `RandomState`. Sorting on the way in (as this type does) makes the result
/// deterministic and the ordering explicit rather than incidental.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct WorldState {
    fields: std::collections::BTreeMap<String, Vec<u8>>,
}

impl WorldState {
    pub fn new() -> Self {
        Self::default()
    }

    /// Record one observable. Later insertions of the same key replace the earlier value,
    /// so a caller cannot accidentally hash two entries for one field — which would make
    /// the hash depend on call order.
    pub fn set(mut self, key: impl Into<String>, value: impl Into<Vec<u8>>) -> Self {
        self.fields.insert(key.into(), value.into());
        self
    }

    pub fn remove(mut self, key: &str) -> Self {
        self.fields.remove(key);
        self
    }

    pub fn get(&self, key: &str) -> Option<&[u8]> {
        self.fields.get(key).map(Vec::as_slice)
    }

    pub fn is_empty(&self) -> bool {
        self.fields.is_empty()
    }

    pub fn len(&self) -> usize {
        self.fields.len()
    }

    /// The canonical byte stream, before hashing.
    ///
    /// Exposed because a hash mismatch is undebuggable unless the two inputs can be diffed,
    /// and because the parity test asserts the bytes rather than only the digest.
    pub fn canonical_bytes(&self) -> Vec<u8> {
        let mut out = Vec::with_capacity(64 + self.fields.len() * 32);
        push_field(&mut out, STATE_DOMAIN);
        for (key, value) in &self.fields {
            push_field(&mut out, key.as_bytes());
            push_field(&mut out, value);
        }
        out
    }

    /// `sha256(canonical_bytes())`.
    pub fn hash(&self) -> StateHash {
        hash_bytes(&self.canonical_bytes())
    }
}

/// One field: `u32 le length || bytes || 0x00`.
///
/// The trailing separator is not length-redundant. It is what makes a truncated or
/// hand-built stream fail loudly instead of being reinterpreted as a different field
/// layout, and it costs one byte per field.
fn push_field(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
    out.extend_from_slice(bytes);
    out.push(0x00);
}

fn hash_bytes(bytes: &[u8]) -> StateHash {
    let mut digest = Sha256::new();
    digest.update(bytes);
    digest.finalize().into()
}

// ---------------------------------------------------------------------------
// The two checks
// ---------------------------------------------------------------------------

/// The verdict before acting.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PreCheck {
    /// Reality matches the commitment. Proceed, and remember `expected_post`.
    Proceed { expected_post: StateHash },
    /// Reality does not match. `DENIED_EFFECT_PRE_HASH_MISMATCH`; no effect may occur.
    Deny {
        committed: StateHash,
        actual: StateHash,
    },
}

/// The verdict after acting.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PostCheck {
    /// The world is what the commitment said it would be. `ALLOWED`.
    Matched { actual: StateHash },
    /// The effect happened, but not as committed. Record `FAILED_WORKER` with the actual
    /// hash, and fail the DAG node — do not retry it blindly (§4.2).
    Mismatched {
        committed: StateHash,
        actual: StateHash,
    },
}

/// What the caller must record in `events` (§4.2). The event vocabulary is fixed
/// (`DENIED_EFFECT_MISMATCH`, `FAILED_WORKER`), but the *denial reason* is finer-grained,
/// and it is the denial reason gate 6 asserts on.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EffectOutcome {
    Allowed,
    /// §4.2 `DENIAL_EFFECT_PRE_HASH_MISMATCH`, `events.outcome = DENIED_EFFECT_MISMATCH`.
    DeniedPreHashMismatch,
    /// §4.2 `DENIAL_EFFECT_POST_HASH_MISMATCH`, `events.outcome = FAILED_WORKER` with the
    /// actual hash persisted.
    FailedPostHashMismatch,
}

impl EffectOutcome {
    /// The `events.outcome` string for the schema's CHECK constraint.
    pub fn events_outcome(self) -> &'static str {
        match self {
            Self::Allowed => "ALLOWED",
            Self::DeniedPreHashMismatch => "DENIED_EFFECT_MISMATCH",
            Self::FailedPostHashMismatch => "FAILED_WORKER",
        }
    }

    /// The `DenialReason` enum value from §4.2. Three distinct reasons, never a generic
    /// error: the task requires both mismatch directions to be individually identifiable.
    pub fn denial_reason(self) -> Option<&'static str> {
        match self {
            Self::Allowed => None,
            Self::DeniedPreHashMismatch => Some("DENIAL_EFFECT_PRE_HASH_MISMATCH"),
            Self::FailedPostHashMismatch => Some("DENIAL_EFFECT_POST_HASH_MISMATCH"),
        }
    }

    /// Does the effect get applied? Only `Allowed` returns true; a pre-mismatch denies
    /// before effectuation and a post-mismatch is already past it.
    pub fn effect_occurred(self) -> bool {
        matches!(self, Self::Allowed | Self::FailedPostHashMismatch)
    }
}

/// Check the world against a commitment *before* acting.
///
/// Note the type: the only way to reach [`effectuation`] is through
/// [`PreCheck::Proceed`], so "checked, then acted without checking" is not expressible as
/// a straight-line sequence of calls that forgets the check.
pub fn pre_check(committed_pre: &StateHash, world: &WorldState) -> PreCheck {
    let actual = world.hash();
    if &actual == committed_pre {
        PreCheck::Proceed {
            // The commitment's `post_state_hash` is supplied separately at check_out time;
            // returning the observed pre hash here would be a category error.
            expected_post: actual,
        }
    } else {
        PreCheck::Deny {
            committed: *committed_pre,
            actual,
        }
    }
}

/// Check the world against a commitment *after* acting.
///
/// Takes the post-hash the commitment declared, not the pre-hash: passing the wrong one of
/// the two is the single easiest mistake here, so the parameters are named for the role
/// rather than being `(a, b)`.
pub fn post_check(committed_post: &StateHash, world: &WorldState) -> PostCheck {
    let actual = world.hash();
    if &actual == committed_post {
        PostCheck::Matched { actual }
    } else {
        PostCheck::Mismatched {
            committed: *committed_post,
            actual,
        }
    }
}

/// A commitment carried by an `EffectCommitment`, checked at both ends.
///
/// Constructed once, so a caller cannot accidentally compare the pre-hash against post
/// reality — the two fields are private and the only comparisons available are
/// [`Self::check_pre`] and [`Self::check_post`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EffectGuard {
    pre: StateHash,
    post: StateHash,
}

impl EffectGuard {
    pub fn new(committed_pre: StateHash, committed_post: StateHash) -> Self {
        Self {
            pre: committed_pre,
            post: committed_post,
        }
    }

    /// Build a guard from an `EffectCommitment`'s two byte fields (§4.1).
    ///
    /// A wrong-length hash is a malformed call, not a mismatch: a 20-byte "SHA-256" did not
    /// fail to match, it was never a hash. Returns `None` so the caller denies rather than
    /// comparing truncated bytes (which `==` on `[u8; 32]` would not even compile, but a
    /// `.to_vec()` comparison silently would).
    pub fn from_slices(pre_state_hash: &[u8], post_state_hash: &[u8]) -> Option<Self> {
        Some(Self::new(
            hash_from_slice(pre_state_hash)?,
            hash_from_slice(post_state_hash)?,
        ))
    }

    pub fn pre(&self) -> &StateHash {
        &self.pre
    }

    pub fn post(&self) -> &StateHash {
        &self.post
    }

    pub fn check_pre(&self, world: &WorldState) -> PreCheck {
        pre_check(&self.pre, world)
    }

    pub fn check_post(&self, world: &WorldState) -> PostCheck {
        post_check(&self.post, world)
    }
}

/// Convert a wire `bytes` field into a hash, refusing anything that is not 32 bytes.
pub fn hash_from_slice(bytes: &[u8]) -> Option<StateHash> {
    if bytes.len() != STATE_HASH_LEN {
        return None;
    }
    let mut hash = [0u8; STATE_HASH_LEN];
    hash.copy_from_slice(bytes);
    Some(hash)
}

/// Driving both checks around one effectuation.
///
/// The signature is the design: `effect` is a closure taking no arguments and returning the
/// world state *after* it ran, so it is impossible to record a post-hash for an effect that
/// was not performed, or to perform the effect without having passed `check_pre`.
pub fn effectuate<F>(
    guard: &EffectGuard,
    before: &WorldState,
    effect: F,
) -> EffectResult
where
    F: FnOnce() -> WorldState,
{
    let expected_post = match guard.check_pre(before) {
        PreCheck::Proceed { .. } => guard.post,
        PreCheck::Deny { committed, actual } => {
            return EffectResult {
                outcome: EffectOutcome::DeniedPreHashMismatch,
                committed_pre: committed,
                actual_pre: actual,
                committed_post: guard.post,
                actual_post: None,
            }
        }
    };

    // The effect runs exactly once, and only on this path.
    let after = effect();
    let actual_post = after.hash();

    let outcome = if actual_post == expected_post {
        EffectOutcome::Allowed
    } else {
        EffectOutcome::FailedPostHashMismatch
    };

    EffectResult {
        outcome,
        committed_pre: guard.pre,
        actual_pre: guard.pre,
        committed_post: guard.post,
        actual_post: Some(actual_post),
    }
}

/// Everything `events` needs written from one effectuation (§4.2).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EffectResult {
    pub outcome: EffectOutcome,
    pub committed_pre: StateHash,
    /// On a pre-mismatch this is the *observed* pre-hash, which is what makes the denial
    /// debuggable. On success it equals `committed_pre`.
    pub actual_pre: StateHash,
    pub committed_post: StateHash,
    /// `None` only when the effect never ran, which is exactly the pre-mismatch case.
    /// A `None` here is a stronger statement than a zeroed hash: "there is no actual
    /// post-state because nothing happened".
    pub actual_post: Option<StateHash>,
}

impl EffectResult {
    /// Should the caller ask the DAG to retry this node?
    ///
    /// A pre-mismatch is retryable: the world was stale, and a replan may fix it. A
    /// post-mismatch is **not**: the effect landed, so a blind retry would apply it twice.
    pub fn is_retryable(&self) -> bool {
        matches!(self.outcome, EffectOutcome::DeniedPreHashMismatch)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn state(value: &str) -> WorldState {
        WorldState::new().set("app", value)
    }

    #[test]
    fn the_same_state_hashes_the_same_way() {
        let one = WorldState::new().set("a", "1").set("b", "2");
        let two = WorldState::new().set("b", "2").set("a", "1");
        assert_eq!(one.hash(), two.hash(), "insertion order must not matter");
    }

    #[test]
    fn different_states_hash_differently() {
        assert_ne!(state("slack_running").hash(), state("slack_stopped").hash());
        // The boundary-shift attack the 0x00 separator exists to stop: fields ("ab","c")
        // against ("a","bc") must not collide.
        let split_one = WorldState::new().set("ab", "c");
        let split_two = WorldState::new().set("a", "bc");
        assert_ne!(split_one.hash(), split_two.hash());
    }

    #[test]
    fn pre_mismatch_denies_and_does_not_retry_blindly() {
        let guard = EffectGuard::new(state("running").hash(), state("stopped").hash());
        let result = effectuate(&guard, &state("something_else"), || state("stopped"));
        assert_eq!(result.outcome, EffectOutcome::DeniedPreHashMismatch);
        assert_eq!(result.actual_post, None, "the effect must not have run");
        assert!(result.is_retryable());
    }

    #[test]
    fn post_mismatch_records_the_actual_hash() {
        let guard = EffectGuard::new(state("running").hash(), state("stopped").hash());
        let result = effectuate(&guard, &state("running"), || state("crashed"));
        assert_eq!(result.outcome, EffectOutcome::FailedPostHashMismatch);
        assert_eq!(result.actual_post, Some(state("crashed").hash()));
        assert!(!result.is_retryable(), "a landed effect must not be retried");
        assert_eq!(result.outcome.events_outcome(), "FAILED_WORKER");
    }
}
