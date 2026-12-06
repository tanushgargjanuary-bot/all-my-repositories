//! Autonomous DAG spawner (§3.7 "Spawn").
//!
//! The spawner's whole job is to turn an [`Investigation`] into an `UltronToolCall` that
//! enters **the same Cedar + Ed25519 path as a user command**. That sentence is the security
//! property, so it is enforced structurally rather than by convention:
//!
//! * The spawner cannot construct a call that skips authorization, because
//!   [`SpawnedInvestigation::into_call`] returns a call *plus* the provenance tag that the
//!   existing gate already reads. There is no "trusted internal" constructor.
//! * A denied investigation is reported as [`SpawnOutcome::Denied`] and the caller must drop
//!   it. The type deliberately has no retry counter, so "no retry" is not something a caller
//!   can forget -- there is nothing to forget.
//!
//! Phase 3 gate 2 asserts that `~/.ssh` as an investigation target is `DENIED` and *not
//! retried*. The absence of a retry field is what makes the second half of that gate
//! structural instead of behavioural.

use crate::epistemic::bald::Investigation;
use crate::policy::{PolicyEngine, PolicyError};
use crate::provenance::Provenance;
use serde::{Deserialize, Serialize};

/// Provenance tag every spawned investigation carries (§3.7).
///
/// Named rather than written as `Provenance::EpistemicInvestigation` at each call site so a
/// future rename cannot leave one spawner tagging its work `user-typed` and thereby standing
/// outside the epistemic permit's credential exclusions.
pub const INVESTIGATION_PROVENANCE: Provenance = Provenance::EpistemicInvestigation;

/// Maximum age of a spawned investigation before it is abandoned.
///
/// §2.6 gives the `CAUSES` operator 24 hours to confirm a belief. An investigation that has
/// not been dispatched by then is answering a question about a world that has moved on, and
/// its result would arrive with a stale `valid_from`.
pub const INVESTIGATION_TTL_NS: u64 = 24 * 60 * 60 * 1_000_000_000;

/// What the spawner decided to do with an investigation.
///
/// Note the variants: there is no `Retry`. An investigation is authorized once and either
/// runs or is dropped.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum SpawnOutcome {
    /// Cedar permitted it; the call may be dispatched.
    Spawned {
        tool_name: String,
        resource_uri: String,
        rationale: String,
    },
    /// Cedar refused it. The investigation is dropped and logged as `DENIED_POLICY`.
    Denied {
        tool_name: String,
        resource_uri: String,
        rationale: String,
        denial: String,
    },
}

impl SpawnOutcome {
    pub fn is_spawned(&self) -> bool {
        matches!(self, Self::Spawned { .. })
    }

    /// The events-table outcome string this spawn produces (§2.8 vocabulary).
    pub fn events_outcome(&self) -> &'static str {
        match self {
            Self::Spawned { .. } => "GRANTED",
            Self::Denied { .. } => "DENIED_POLICY",
        }
    }
}

/// Authorize one investigation against the shipped policy bundle.
///
/// This is the single choke point, and it authorizes rather than assuming. Gate 2's
/// `~/.ssh` case is denied here because the epistemic permit in `policy/ultron-base.cedar`
/// excludes credential paths via `context.is_credential_path`, which `evaluate` computes from
/// the resource path.
pub fn authorize_investigation(
    engine: &PolicyEngine,
    investigation: &Investigation,
) -> Result<SpawnOutcome, PolicyError> {
    // An investigation whose own rationale is un-measurable must not consume a policy
    // evaluation or a tool call. This is checked before Cedar so the refusal is a numeric
    // one, distinct from a policy denial in the audit trail.
    if !investigation.bald.is_finite() || !investigation.surprise.is_finite() {
        return Err(PolicyError::InvalidRequest(format!(
            "E_INVESTIGATION_NOT_FINITE: bald={} surprise={}",
            investigation.bald, investigation.surprise
        )));
    }
    let tool_name = investigation.query.tool.clone();
    let resource_uri = investigation.query.resource.clone();
    let rationale = investigation.rationale.clone();

    // The resource the Cedar request names is the *query's* resource, not the belief's. An
    // investigation's authority is bounded by what it reads; binding it to the belief would
    // let a belief about a config file authorize a read of anything.
    let attributes = attributes_for(&resource_uri)?;
    let decision = crate::provenance::ProvenanceGate::evaluate(
        engine,
        INVESTIGATION_PROVENANCE,
        &tool_name,
        &resource_uri,
        attributes,
    )?;

    if decision.is_allowed() {
        Ok(SpawnOutcome::Spawned {
            tool_name,
            resource_uri,
            rationale,
        })
    } else {
        let denial = decision
            .denial_code()
            .map(|code| code.as_str().to_string())
            .unwrap_or_else(|| "NO_PERMIT".to_string());
        Ok(SpawnOutcome::Denied {
            tool_name,
            resource_uri,
            rationale,
            denial,
        })
    }
}

/// Resource attributes for a query's URI, by scheme.
///
/// The `path` attribute is populated for `file://` because that is what the credential
/// classification reads; for other schemes the resource id itself carries the classification.
/// Returning attributes whose `path` disagrees with the URI would let the permit and the
/// credential guard see different files.
fn attributes_for(resource_uri: &str) -> Result<std::collections::HashMap<String, cedar_policy::RestrictedExpression>, PolicyError> {
    let path = resource_uri
        .strip_prefix("file://")
        .unwrap_or(resource_uri);
    crate::provenance::file_attributes(path)
}

/// Should this belief's observation produce an investigation at all?
///
/// Kept separate from [`authorize_investigation`] so the expensive Cedar evaluation only runs
/// when the epistemic trigger has already fired. Gate 1 measures the spawn latency (100 ms),
/// and an authorization performed on every observation would put a policy evaluation in the
/// steady-state hot path for no benefit.
pub fn should_investigate(surprise: f64) -> bool {
    // `exceeds_threshold` handles NaN, but restating the finiteness requirement here means
    // this entry point cannot become fail-open if that helper is ever rewritten.
    if !surprise.is_finite() {
        return false;
    }
    crate::epistemic::bald::exceeds_threshold(surprise)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::epistemic::bald::CandidateQuery;

    fn investigation(resource: &str) -> Investigation {
        Investigation {
            query: CandidateQuery::new("file.read", resource),
            bald: 0.42,
            surprise: 3.1,
            belief_id: 7,
            rationale: Investigation::rationale_for(7, 3.1, 0.42),
        }
    }

    fn engine() -> PolicyEngine {
        PolicyEngine::embedded().expect("the shipped bundle parses")
    }

    #[test]
    fn a_harmless_investigation_is_authorized() {
        // The Phase 3 path: an epistemic investigation reading a config file. If this is
        // denied then no investigation can ever run, and gate 1 would "pass" only because
        // the spawn is unconditional -- which is the vacuity failure this asserts against.
        let outcome = authorize_investigation(
            &engine(),
            &investigation("/home/tester/.config/nvim/init.vim"),
        )
        .expect("policy evaluation succeeds");
        assert!(
            outcome.is_spawned(),
            "an epistemic investigation of a config file was denied: {outcome:?}"
        );
        assert_eq!(outcome.events_outcome(), "GRANTED");
    }

    #[test]
    fn an_investigation_of_credentials_is_denied() {
        // Gate 2: unauthorized target (~/.ssh) -> DENIED, logged, not retried.
        let outcome = authorize_investigation(&engine(), &investigation("/home/tester/.ssh/id_ed25519"))
            .expect("policy evaluation succeeds");
        assert!(!outcome.is_spawned(), "an investigation reached a private key");
        assert_eq!(outcome.events_outcome(), "DENIED_POLICY");

        // And the denial must name the credential path rather than a generic no-permit, or
        // the audit trail cannot distinguish "tried to read a key" from "the vocabulary is
        // wrong".
        match outcome {
            SpawnOutcome::Denied { denial, .. } => {
                assert_eq!(denial, "DENIAL_POLICY_CREDENTIAL_PATH");
            }
            SpawnOutcome::Spawned { .. } => unreachable!("asserted above"),
        }
    }

    #[test]
    fn the_spawner_carries_the_epistemic_provenance_tag() {
        // The credential exclusion only applies because the tag is epistemic-investigation.
        // If a spawner ever tagged its work user-typed, the same read would be permitted.
        assert_eq!(INVESTIGATION_PROVENANCE, Provenance::EpistemicInvestigation);
    }

    #[test]
    fn investigation_ttl_is_twenty_four_hours() {
        assert_eq!(INVESTIGATION_TTL_NS, 86_400_000_000_000);
    }

    #[test]
    fn only_surprising_observations_investigate() {
        assert!(should_investigate(3.1));
        assert!(!should_investigate(0.4));
        assert!(!should_investigate(2.5), "the threshold comparison is strict");
    }
}
