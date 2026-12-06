pub mod dag;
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
