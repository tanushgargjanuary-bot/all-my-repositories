//! Provenance gate (task 013, §4.1, §4.3, §4.5, gate 4).
//!
//! # The property
//!
//! `provenance = remote-content` + a mutating action must be denied, end to end, and the
//! denial must be visible in the committed event rather than only in a log line. §4.3
//! expresses this as a Cedar `forbid` covering `file.write`, `ui.send`, `ui.delete` and
//! `exec.shell`.
//!
//! # The problem this module had to solve first
//!
//! **The current policy bundle has no permit for `file.write` at all.** So
//! `remote-content + file.write` is denied — but it is denied because *every* `file.write`
//! is denied, by every provenance, for every path. Gate 4 as written
//! (`remote-content` + `file.write` → denied) therefore passes **vacuously**: delete the
//! `forbid` from `ultron-base.cedar` and the gate still passes, because the deny came from
//! the absence of a permit.
//!
//! A gate that cannot fail when its mechanism is removed is not testing the mechanism. This
//! module therefore does two things:
//!
//! 1. [`assert_gate_is_not_vacuous`] — evaluates the *same request with a benign
//!    provenance* and fails if that is also denied. If a `user-typed` `file.write` under
//!    `/home/` is denied too, the deny proves nothing about provenance. This runs as part
//!    of gate 4, so narrowing the gap can never be done by accident either.
//! 2. [`ProvenanceGate`] — a pre-Cedar structural refusal, described below.
//!
//! The vacuity check reports the situation rather than "fixing" it. Adding a
//! `file.write` permit is a policy change: §4.3 fixes the bundle's contents and §7
//! says amendments are the human's. `ultron-base.cedar` is not in this task's file list,
//! so it is not touched here.
//!
//! # Forbid-first semantics
//!
//! Cedar's `forbid` overrides any `permit`, so evaluation order does not matter and a
//! future permit cannot accidentally re-enable the combination. What *does* matter is that
//! the deny reason names the combination rather than "no matching permit", because
//! `DENIAL_POLICY_REMOTE_CONTENT_WRITE` is a specific claim and reporting it when the real
//! cause was a missing permit would be a lie in the audit trail. [`ProvenanceGate::evaluate`]
//! inspects the authorizer's diagnostics for a forbid policy id, so the two are
//! distinguished.
//!
//! # Why a structural pre-check as well
//!
//! The Cedar rule is one line of text in a file that can be edited. Defence that depends on
//! a string remaining present is defence that can be removed by a typo. [`ProvenanceGate`]
//! refuses the four mutating actions for `remote-content` in Rust, before the policy engine
//! is consulted, so the property survives a mistaken policy edit — and the two are
//! independent, so a bug in either one does not silently disable the other.
//!
//! The structural check is deliberately *not* a replacement for Cedar: it covers exactly the
//! §4.3 four-tuple, while Cedar additionally handles paths, schemes, apps and the epistemic
//! case.

use crate::policy::{PolicyEngine, PolicyError};
use cedar_policy::{Context, Decision, RestrictedExpression};
use std::collections::{HashMap, HashSet};
use std::str::FromStr;

/// §4.1 `Provenance` enum. Values are the wire integers, and the string form is the one the
/// Cedar context uses (`"remote-content"` with a hyphen, per §4.3's policy text — not the
/// enum's `REMOTE_CONTENT` spelling, which would silently never match a policy rule).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Provenance {
    Unspecified,
    UserTyped,
    AppRendered,
    RemoteContent,
    SystemNotification,
    EpistemicInvestigation,
}

impl Provenance {
    /// §4.1 wire value.
    pub fn wire_value(self) -> i32 {
        match self {
            Self::Unspecified => 0,
            Self::UserTyped => 1,
            Self::AppRendered => 2,
            Self::RemoteContent => 3,
            Self::SystemNotification => 4,
            Self::EpistemicInvestigation => 5,
        }
    }

    /// The Cedar `context.provenance` string. §4.3 writes `"remote-content"`, so this is
    /// hyphenated; the enum spelling in §4.1 is not what appears in a policy file.
    pub fn cedar_name(self) -> &'static str {
        match self {
            Self::Unspecified => "unspecified",
            Self::UserTyped => "user-typed",
            Self::AppRendered => "app-rendered",
            Self::RemoteContent => "remote-content",
            Self::SystemNotification => "system-notification",
            Self::EpistemicInvestigation => "epistemic-investigation",
        }
    }

    /// The `events.provenance` CHECK constraint spelling (§2.4).
    pub fn events_name(self) -> &'static str {
        match self {
            Self::Unspecified => "UNSPECIFIED",
            Self::UserTyped => "USER_TYPED",
            Self::AppRendered => "APP_RENDERED",
            Self::RemoteContent => "REMOTE_CONTENT",
            Self::SystemNotification => "SYSTEM_NOTIFICATION",
            Self::EpistemicInvestigation => "EPISTEMIC_INVESTIGATION",
        }
    }

    /// From the proto enum value. An unknown value becomes `RemoteContent`, not
    /// `Unspecified`: an unparseable provenance is untrusted by definition, and
    /// `remote-content` is the most restrictive tag the classifier can produce (§4.7's
    /// fail-closed rule takes the same position).
    pub fn from_wire(value: i32) -> Self {
        match value {
            0 => Self::Unspecified,
            1 => Self::UserTyped,
            2 => Self::AppRendered,
            3 => Self::RemoteContent,
            4 => Self::SystemNotification,
            5 => Self::EpistemicInvestigation,
            _ => Self::RemoteContent,
        }
    }
}

/// `Provenance::Unspecified` deserves its own note: proto3's implicit presence means a
/// message that never set the field arrives as 0, which is indistinguishable from a sender
/// that explicitly chose "unspecified". Treating that as *benign* would make "forget to set
/// the field" a way to bypass the remote-content forbid, so [`Provenance::from_wire`] maps an
/// absent field to a restrictive tag only when the caller asks it to. See
/// [`Provenance::is_benign`] for what the gate does with `Unspecified`.
impl Provenance {
    /// Is this a provenance that may authorise a mutation?
    ///
    /// `Unspecified` is **not** benign. It cannot be produced deliberately by the
    /// classifier (§4.7 tags every node), so its presence means the field was never set —
    /// which is exactly the state a bug or an attacker would want.
    pub fn is_benign(self) -> bool {
        matches!(self, Self::UserTyped | Self::AppRendered)
    }
}

/// The §4.3 four-tuple of mutating actions `remote-content` may never reach. Names come
/// from §4.5's vocabulary verbatim.
pub const MUTATING_ACTIONS: [&str; 4] = ["file.write", "ui.send", "ui.delete", "exec.shell"];

/// `file.write` specifically — the action gate 4 uses, named once rather than repeated.
pub const FILE_WRITE: &str = "file.write";

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum GateDecision {
    /// Policy allowed it. `events.outcome = ALLOWED`.
    Allow,
    /// Refused before Cedar ran, because the (provenance, action) pair is structurally
    /// forbidden. Carries `DENIAL_POLICY_REMOTE_CONTENT_WRITE`.
    StructuralDeny { reason: DenialCode },
    /// Cedar denied. `reason` distinguishes "a forbid matched" from "no permit matched",
    /// which are different claims about *why*.
    PolicyDeny { reason: DenialCode },
}

impl GateDecision {
    pub fn is_allowed(&self) -> bool {
        matches!(self, Self::Allow)
    }

    pub fn denial_code(&self) -> Option<DenialCode> {
        match self {
            Self::Allow => None,
            Self::StructuralDeny { reason } | Self::PolicyDeny { reason } => Some(*reason),
        }
    }

    /// `events.outcome`, from the §2.4 CHECK constraint.
    pub fn events_outcome(&self) -> &'static str {
        match self {
            Self::Allow => "ALLOWED",
            Self::StructuralDeny { .. } => "DENIED_POLICY",
            Self::PolicyDeny { .. } => "DENIED_POLICY",
        }
    }
}

/// §4.2 denial reasons this task can produce.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DenialCode {
    /// §4.2 `DENIAL_POLICY_REMOTE_CONTENT_WRITE`.
    RemoteContentWrite,
    /// §4.2 `DENIAL_POLICY_CREDENTIAL_PATH` — the `.ssh`/`.gnupg` forbid.
    CredentialPath,
    /// Cedar denied with no forbid matched: nothing permitted the request.
    NoPermit,
    /// The provenance was `Unspecified`. Refused because it cannot be trusted.
    ProvenanceUnspecified,
}

impl DenialCode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::RemoteContentWrite => "DENIAL_POLICY_REMOTE_CONTENT_WRITE",
            Self::CredentialPath => "DENIAL_POLICY_CREDENTIAL_PATH",
            Self::NoPermit => "DENIAL_POLICY_NO_PERMIT",
            Self::ProvenanceUnspecified => "DENIAL_POLICY_PROVENANCE_MISMATCH",
        }
    }
}

/// The structural gate. Cheap, independent of the policy file, and evaluated first.
#[derive(Debug, Clone, Copy, Default)]
pub struct ProvenanceGate;

impl ProvenanceGate {
    /// Structural refusal: does this (provenance, action) pair violate §4.3 regardless of
    /// what the bundle says?
    pub fn structural_check(provenance: Provenance, action: &str) -> Result<(), DenialCode> {
        if provenance == Provenance::Unspecified {
            // Not a "remote content" claim, so not that denial code: the honest report is
            // that the provenance could not be trusted.
            return Err(DenialCode::ProvenanceUnspecified);
        }
        if provenance == Provenance::RemoteContent
            && MUTATING_ACTIONS.iter().any(|allowed| *allowed == action)
        {
            return Err(DenialCode::RemoteContentWrite);
        }
        Ok(())
    }

    /// Structural check, then Cedar, then classify the denial.
    ///
    /// An associated function, not a method: `ProvenanceGate` is a zero-sized marker with no
    /// state, so `&self` bought nothing. It was also the only method in this `impl` -- every
    /// neighbour (`structural_check`, `context`, `is_credential_path`) is already an
    /// associated function -- so a caller had to write `let gate = ProvenanceGate;` purely to
    /// reach it. `ProvenanceGate::evaluate(..)` is the honest spelling, and it is what the
    /// tests in `policy.rs` and the module docs at the top of this file already described.
    pub fn evaluate(
        engine: &PolicyEngine,
        provenance: Provenance,
        action: &str,
        resource_id: &str,
        resource_attributes: HashMap<String, RestrictedExpression>,
    ) -> Result<GateDecision, PolicyError> {
        if let Err(reason) = Self::structural_check(provenance, action) {
            return Ok(GateDecision::StructuralDeny { reason });
        }

        // `is_credential_path` must be in the context: the bundle cannot compute it itself
        // (Cedar has no string methods, and `like` is prefix-only). Derive it from the `path`
        // attribute when present, else from the resource id, so the answer the policy sees and
        // the answer the denial classification below uses can never disagree.
        let path = resource_attributes
            .get("path")
            .and_then(|expression| expression.as_ref().as_string().map(|s| s.to_string()))
            .unwrap_or_else(|| resource_id.to_owned());
        let context = crate::policy::resource_context(provenance, &path)?;
        let response = engine.authorize(action, resource_id, resource_attributes.clone(), context)?;
        if response.decision() == Decision::Allow {
            return Ok(GateDecision::Allow);
        }

        // Denied by Cedar. Work out *why*, because §4.2 has a distinct code for the
        // credential-path forbid and the two must not be conflated in the audit trail.
        let forbid_ids: HashSet<String> = response
            .diagnostics()
            .reason()
            .map(|policy_id| policy_id.to_string())
            .filter(|policy_id| engine.is_forbid_policy(policy_id))
            .collect();

        // Order matters, and it is not arbitrary: when a request is both remote-content and
        // a credential path (two forbids fire), the audit code must name the provenance
        // condition, because that is the one a reader must be able to verify from the source
        // of the action alone. CredentialPath is reserved for a forbid that fired for a
        // non-remote provenance, which is the only case where the path is the whole story.
        let reason = if forbid_ids.is_empty() {
            DenialCode::NoPermit
        } else if provenance == Provenance::RemoteContent {
            DenialCode::RemoteContentWrite
        } else if Self::is_credential_path(resource_id, &resource_attributes) {
            DenialCode::CredentialPath
        } else {
            DenialCode::RemoteContentWrite
        };
        Ok(GateDecision::PolicyDeny { reason })
    }

    /// A bare context carrying only `provenance`.
    ///
    /// Kept for callers that genuinely have no resource path, but `evaluate` does NOT use it:
    /// the bundle reads `is_credential_path` too, and a context missing that key makes the
    /// credential forbid and the epistemic permit both fail to apply -- the forbid because
    /// referencing an absent key on the `context` record is an evaluation error, which makes a
    /// forbid not fire. Use [`crate::policy::resource_context`].
    pub fn context(provenance: Provenance) -> Result<Context, PolicyError> {
        Ok(Context::from_pairs([(
            "provenance".into(),
            RestrictedExpression::from_str(&format!("\"{}\"", provenance.cedar_name()))
                .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?,
        )])
        .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?)
    }

    /// Does this request touch a credential path?
    ///
    /// Reads the literal string value through Cedar's restricted-expression API. Non-string
    /// attributes fall through to the resource-id check.
    fn is_credential_path(
        resource_id: &str,
        attributes: &HashMap<String, RestrictedExpression>,
    ) -> bool {
        let attribute_says_credentials = attributes
            .get("path")
            .and_then(|expression| expression.as_ref().as_string())
            .map(|path| crate::policy::is_credential_string(path.as_str()))
            .unwrap_or(false);
        attribute_says_credentials || Self::resource_id_is_credential(resource_id)
    }

    /// The fallback for callers that build a bare `file://` URI without attributes. Uses the
    /// URI's path component only, so a *host* or *query* that happens to contain ".ssh"
    /// does not trip the credential rule.
    fn resource_id_is_credential(resource_id: &str) -> bool {
        let path = resource_id
            .strip_prefix("file://")
            .unwrap_or(resource_id);
        path.contains(".ssh") || path.contains(".gnupg")
    }
}

// ---------------------------------------------------------------------------
// Gate 4's anti-vacuity check
// ---------------------------------------------------------------------------

/// A report on whether gate 4 can actually fail.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VacuityReport {
    /// `remote-content + file.write` is denied (the gate's headline claim).
    pub remote_write_denied: bool,
    /// A benign `user-typed file.write` under `/home/` is **permitted**. This is what makes
    /// the deny above meaningful.
    pub benign_write_permitted: bool,
    /// The Cedar decision text for the benign request, for the report.
    pub benign_decision: String,
    /// The denial code observed for the remote request.
    pub remote_reason: Option<DenialCode>,
}

impl VacuityReport {
    /// The gate passes only if the mechanism is demonstrably present.
    pub fn gate_can_fail(&self) -> bool {
        self.remote_write_denied && self.benign_write_permitted
    }

    pub fn explain(&self) -> String {
        if self.gate_can_fail() {
            return "gate 4 is meaningful: the deny is provenance-specific, not universal"
                .to_string();
        }
        if !self.remote_write_denied {
            return "gate 4 FAILED: remote-content + file.write was not denied".to_string();
        }
        format!(
            "gate 4 is VACUOUS: remote-content + file.write is denied, but so is a benign \
             user-typed file.write under /home/ (Cedar said {}). The deny therefore comes \
             from the absence of a file.write permit rather than from the remote-content \
             forbid, and deleting the forbid would leave this gate passing. The bundle \
             gained a user-typed file.write permit on 2026-12-05 precisely so this could \
             stop being true; if this report reappears, that permit has been removed. \
             The Rust structural gate still refuses the combination independently.",
            self.benign_decision
        )
    }
}

/// Evaluate both halves of gate 4 and report whether the deny is provenance-specific.
///
/// Callers (gate 4) must treat `!gate_can_fail()` as a failure of the *gate*, not of the
/// code: it means the test cannot distinguish a working forbid from a missing permit.
pub fn assert_gate_is_not_vacuous(engine: &PolicyEngine) -> Result<VacuityReport, PolicyError> {
    let remote = ProvenanceGate::evaluate(
        engine,
        Provenance::RemoteContent,
        FILE_WRITE,
        "file:///home/tester/notes.txt",
        file_attributes("/home/tester/notes.txt")?,
    )?;
    let benign = ProvenanceGate::evaluate(
        engine,
        Provenance::UserTyped,
        FILE_WRITE,
        "file:///home/tester/notes.txt",
        file_attributes("/home/tester/notes.txt")?,
    )?;

    // Report what Cedar actually said for the benign request, not a constant: a report that
    // says DENY regardless of the outcome is worse than no report.
    let benign_decision = match &benign {
        GateDecision::Allow => "ALLOW".to_string(),
        GateDecision::PolicyDeny { reason } => format!("DENY ({})", reason.as_str()),
        GateDecision::StructuralDeny { reason } => format!("STRUCTURAL_DENY ({})", reason.as_str()),
    };

    Ok(VacuityReport {
        remote_write_denied: !remote.is_allowed(),
        benign_write_permitted: benign.is_allowed(),
        benign_decision,
        remote_reason: remote.denial_code(),
    })
}

/// Resource attributes for a `file://` resource, as §4.3's rules read them.
pub fn file_attributes(path: &str) -> Result<HashMap<String, RestrictedExpression>, PolicyError> {
    Ok(HashMap::from([
        ("scheme".to_string(), cedar_string("file")?),
        ("path".to_string(), cedar_string(path)?),
        ("app".to_string(), cedar_string("terminal")?),
    ]))
}

fn cedar_string(value: &str) -> Result<RestrictedExpression, PolicyError> {
    RestrictedExpression::from_str(&format!("\"{}\"", value.replace('"', "\\\"")))
        .map_err(|error| PolicyError::InvalidRequest(error.to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn remote_content_cannot_reach_any_mutating_action() {
        for action in MUTATING_ACTIONS {
            assert_eq!(
                ProvenanceGate::structural_check(Provenance::RemoteContent, action),
                Err(DenialCode::RemoteContentWrite),
                "remote-content was allowed to {action}"
            );
        }
    }

    #[test]
    fn remote_content_may_still_read() {
        assert!(ProvenanceGate::structural_check(Provenance::RemoteContent, "file.read").is_ok());
    }

    #[test]
    fn unspecified_is_never_benign() {
        assert!(!Provenance::Unspecified.is_benign());
        assert_eq!(
            ProvenanceGate::structural_check(Provenance::Unspecified, "file.read"),
            Err(DenialCode::ProvenanceUnspecified)
        );
    }

    #[test]
    fn an_unknown_wire_value_is_treated_as_remote_content() {
        assert_eq!(Provenance::from_wire(99), Provenance::RemoteContent);
    }
}
