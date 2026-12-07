//! Epistemic engine (Phase 3, §3.7).
//!
//! The chain is: **observation -> surprise -> BALD -> investigation -> Cedar -> DAG node**.
//!
//! ```text
//! publish.rs   the observation that touches a belief
//! beta.rs      the Beta posterior the surprise is measured against
//! bald.rs      surprise, the BALD ensemble, and query selection
//! spawner.rs   authorization: the spawned Intent enters the same Cedar path as a user command
//! decay.rs     gamma-decay and ACTIVE -> EXPIRED
//! ```
//!
//! ## What this module deliberately does not do
//!
//! * It does not touch SQLite. The memory worker owns the single write queue; the epistemic
//!   engine reads a belief, computes, and hands back a decision. Giving the engine a
//!   connection would create a second writer and break the write-skew impossibility argument
//!   in §2.6.
//! * It does not sleep, poll, or own a thread. The 100 ms spawn budget in gate 1 is a
//!   property of the caller's scheduling; a background thread here would make the latency
//!   unmeasurable and the audit trail untraceable.
//! * It does not retry. A denied investigation is dropped (§3.7), and
//!   [`spawner::SpawnOutcome`] has no variant that would let a caller loop.
//!
//! ## The one invariant
//!
//! Curiosity is not authority. Every path from an observation to an effect goes through
//! [`spawner::authorize_investigation`], which calls the same `ProvenanceGate::evaluate` that
//! a keystroke-driven Intent uses. There is no privileged constructor for a "system" call.

pub mod bald;
pub mod beta;
pub mod decay;
pub mod spawner;

pub use bald::{
    argmax_bald, bald_score, bootstrap_ensemble, ensemble_spread, exceeds_threshold, surprise,
    CandidateQuery, Investigation, ACTIONABLE_MAX_CONFIDENCE, ACTIONABLE_MIN_CONFIDENCE,
    BALD_ENSEMBLE_SIZE, MIN_ACTIONABLE_SPREAD, SURPRISE_THRESHOLD,
};
pub use beta::{
    ln_beta, ln_gamma, BetaPosterior, CONFIDENCE_SCALE, CRITICAL_CONTRADICTION_CONFIDENCE,
    MAX_PSEUDO_COUNT,
};
pub use decay::{
    classify, expiry_time_ns, is_expired, score, superseded_decay_rate, DecayClass,
    DEFAULT_DECAY_RATE, EXPIRY_SCORE, SUPERSEDE_DECAY_MULTIPLIER, TAU_NS,
};
pub use spawner::{
    authorize_investigation, should_investigate, SpawnOutcome, INVESTIGATION_PROVENANCE,
    INVESTIGATION_TTL_NS,
};
