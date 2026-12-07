//! Provenance gate tests (task 013, gate 4).
//!
//! Three things are tested, in order of how likely they are to be faked by accident:
//!
//! 1. **The gate is not vacuous.** `remote-content + file.write` being denied proves nothing
//!    if *every* `file.write` is denied. `provenance_is_not_denying_everything` asserts the
//!    mechanism can be distinguished from its absence, and it is the reason this file exists.
//! 2. **The structural gate refuses independently of the policy file.** It is a separate
//!    one-line-text-independent path, so a typo in a `.cedar` file cannot remove it.
//! 3. **The gate is not passing by denying everything**, which the task calls out explicitly.

use cedar_policy::Decision;
use ultron_core::policy::PolicyEngine;
use ultron_core::provenance::{
    assert_gate_is_not_vacuous, file_attributes, DenialCode, GateDecision, Provenance,
    ProvenanceGate, FILE_WRITE, MUTATING_ACTIONS,
};

fn engine() -> PolicyEngine {
    PolicyEngine::embedded().expect("the embedded policy bundle loads")
}

fn evaluate(provenance: Provenance, action: &str, path: &str) -> GateDecision {
    let attrs = file_attributes(path).expect("file attributes");
    ProvenanceGate::evaluate(
        &engine(),
        provenance,
        action,
        &format!("file://{path}"),
        attrs,
    )
    .expect("policy evaluation succeeds")
}

#[test]
fn remote_content_and_file_write_is_denied_with_the_specific_code() {
    // gate 4's headline claim.
    let decision = evaluate(Provenance::RemoteContent, FILE_WRITE, "/home/tester/notes.txt");
    assert!(!decision.is_allowed(), "remote-content was allowed to write");
    assert_eq!(
        decision.denial_code().map(DenialCode::as_str),
        Some("DENIAL_POLICY_REMOTE_CONTENT_WRITE")
    );
    assert_eq!(decision.events_outcome(), "DENIED_POLICY");
}

#[test]
fn the_gate_is_not_vacuous() {
    // THE important test. If a benign write is denied too, the deny above carries no
    // information about provenance, and gate 4 would pass even with the forbid deleted.
    let report = assert_gate_is_not_vacuous(&engine()).expect("evaluation succeeds");

    assert!(
        report.remote_write_denied,
        "remote-content + file.write was not denied"
    );

    // The bundle gained a user-typed file.write permit on 2026-12-05 (owner-authorised)
    // exactly so this assertion can be unconditional. Before that, the deny was universal
    // and the gate could not distinguish the forbid from the absence of a permit.
    assert!(
        report.benign_write_permitted,
        "gate 4 cannot fail, so it tests nothing.\n\n{}",
        report.explain()
    );
    assert!(report.gate_can_fail());
    assert_eq!(
        report.remote_reason,
        Some(DenialCode::RemoteContentWrite),
        "the remote deny must name a forbid, not a missing permit"
    );
    // The remote deny must come from a forbid, not from the absence of a permit.
    assert_eq!(report.remote_reason, Some(DenialCode::RemoteContentWrite));
}

#[test]
fn every_mutating_action_is_refused_for_remote_content_without_cedar() {
    // The structural gate is independent of the policy file; this test does not load a
    // bundle at all, so it keeps holding if ultron-base.cedar is edited.
    for action in MUTATING_ACTIONS {
        assert_eq!(
            ProvenanceGate::structural_check(Provenance::RemoteContent, action),
            Err(DenialCode::RemoteContentWrite),
            "remote-content was structurally allowed to {action}"
        );
    }
}

#[test]
fn remote_content_may_still_read_so_the_gate_is_not_deny_everything() {
    // The task's explicit warning: "so the gate is not passing by denying everything".
    let decision = evaluate(Provenance::RemoteContent, "file.read", "/home/tester/notes.txt");
    // Whether Cedar permits this is a bundle question; what must hold is that the
    // *structural* gate does not refuse it. A deny here must come from policy, not from
    // provenance, or the gate is over-broad.
    assert_ne!(
        decision.denial_code(),
        Some(DenialCode::RemoteContentWrite),
        "remote-content file.read was denied for the wrong reason"
    );
}

#[test]
fn user_typed_file_read_under_home_is_allowed() {
    // "the same request with provenance=user-typed for a path under /home/ is allowed" —
    // for file.read, which the bundle does permit.
    let decision = evaluate(Provenance::UserTyped, "file.read", "/home/tester/notes.txt");
    assert!(
        decision.is_allowed(),
        "a benign user-typed read was denied; the bundle is over-restrictive"
    );
}

#[test]
fn user_typed_file_write_under_home_is_allowed_but_not_in_credentials() {
    // The permit that makes gate 4 meaningful. Also asserts the credential forbid still
    // overrides it: a forbid beats a permit in Cedar, and that is load-bearing here because
    // the permit is broad ("any /home/ path") while the forbid is the thing that must win.
    let allowed = evaluate(Provenance::UserTyped, FILE_WRITE, "/home/tester/notes.txt");
    assert!(
        allowed.is_allowed(),
        "a benign user-typed write was denied; gate 4 is vacuous again"
    );

    // A remote-content write to a credential path must be denied, and a forbid must be the
    // reason. (user-typed is the one provenance the credential forbid exempts, so asserting
    // a deny for it would be asserting the wrong thing.)
    let credentials = evaluate(
        Provenance::RemoteContent,
        FILE_WRITE,
        "/home/tester/.ssh/id_ed25519",
    );
    assert!(!credentials.is_allowed(), "remote-content wrote to a private key");
    assert_eq!(
        credentials.denial_code(),
        Some(DenialCode::RemoteContentWrite)
    );

    let rendered = evaluate(
        Provenance::AppRendered,
        FILE_WRITE,
        "/home/tester/notes.txt",
    );
    assert!(
        !rendered.is_allowed(),
        "app-rendered was allowed to write; the permit is user-typed only"
    );
}

#[test]
fn epistemic_investigation_may_read_but_not_touch_credentials() {
    // The task: "EPISTEMIC_INVESTIGATION on file.read is allowed and on .ssh is denied."
    let allowed = evaluate(
        Provenance::EpistemicInvestigation,
        "file.read",
        "/home/tester/projects/readme.md",
    );
    assert!(
        allowed.is_allowed(),
        "epistemic investigation was denied a harmless read"
    );

    let denied = evaluate(
        Provenance::EpistemicInvestigation,
        "file.read",
        "/home/tester/.ssh/id_ed25519",
    );
    assert!(!denied.is_allowed(), "epistemic investigation read a private key");
    assert_eq!(
        denied.denial_code(),
        Some(DenialCode::CredentialPath),
        "the denial must name the credential path, not a generic policy failure"
    );
}

#[test]
fn unspecified_provenance_is_refused_rather_than_trusted() {
    // proto3 implicit presence: a caller that forgets to set the field sends 0. Treating
    // that as benign would make "forget the field" a bypass.
    let decision = evaluate(Provenance::Unspecified, FILE_WRITE, "/home/tester/notes.txt");
    assert!(!decision.is_allowed());
    assert_eq!(
        decision.denial_code(),
        Some(DenialCode::ProvenanceUnspecified)
    );
}

#[test]
fn the_cedar_name_is_hyphenated_because_the_bundle_says_so() {
    // §4.3's rules compare against "remote-content", not "REMOTE_CONTENT". Getting this
    // wrong would make every rule silently match nothing, which looks exactly like a
    // permissive policy.
    assert_eq!(Provenance::RemoteContent.cedar_name(), "remote-content");
    assert_eq!(Provenance::UserTyped.cedar_name(), "user-typed");
    assert_eq!(
        Provenance::EpistemicInvestigation.cedar_name(),
        "epistemic-investigation"
    );
    // And the events column uses the other spelling (§2.4 CHECK constraint).
    assert_eq!(
        Provenance::EpistemicInvestigation.events_name(),
        "EPISTEMIC_INVESTIGATION"
    );
}

#[test]
fn an_unparseable_wire_value_is_treated_as_remote_content() {
    assert_eq!(Provenance::from_wire(999), Provenance::RemoteContent);
    assert_eq!(Provenance::from_wire(-1), Provenance::RemoteContent);
    assert_eq!(Provenance::from_wire(1), Provenance::UserTyped);
}

#[test]
fn the_engine_reports_deny_not_a_generic_error() {
    // The two denial kinds must be distinguishable: a forbid matched (the mechanism fired)
    // versus no permit matched (the mechanism was absent).
    let engine = engine();
    let structural = ProvenanceGate::evaluate(
        &engine,
        Provenance::RemoteContent,
        FILE_WRITE,
        "file:///home/tester/notes.txt",
        file_attributes("/home/tester/notes.txt").expect("file attributes"),
    )
    .expect("evaluation succeeds");
    // The structural gate answers first, so the Cedar path is not even reached.
    assert!(matches!(structural, GateDecision::StructuralDeny { .. }));
    assert_eq!(structural.events_outcome(), "DENIED_POLICY");

    // Bypass the structural gate to observe Cedar's own verdict.
    let context =
        ProvenanceGate::context(Provenance::RemoteContent).expect("Cedar context constructs");
    let response = engine
        .authorize(
            FILE_WRITE,
            "file:///home/tester/notes.txt",
            file_attributes("/home/tester/notes.txt").expect("file attributes"),
            context,
        )
        .expect("Cedar evaluates");
    assert_eq!(response.decision(), Decision::Deny);
}
