// Phase 2 (§4.7): accessibility-tree provenance classification.
pub mod a11y;
pub mod dag;
// Phase 3 (§3.7): the epistemic engine. Declared here for the same reason as the Phase 1
// modules -- an undeclared module is unreachable no matter how complete it is.
pub mod epistemic;
// Phase 2 (§4.4): the per-resource lease manager and its fencing tokens.
pub mod fencing;
// Phase 2 (§5.2): Gamescope lifecycle and zwlr_virtual_pointer_v1 injection.
pub mod gamescope;
// Task 012 declares only `src/effect.rs` and its test; unreachable without this line.
pub mod effect;
// Task 011 declares only `src/nonce.rs` and its test; the module is unreachable without
// this line. Called out in the commit message as the single deviation.
pub mod nonce;
pub mod policy;
// Task 013 declares only `src/provenance.rs` and its test; unreachable without this line.
pub mod provenance;
pub mod signing;

pub use dag::{run_spine, SpineError, SpineResult};
