use cedar_policy::{Context, Decision, RestrictedExpression};
use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;
use ultron_core::policy::PolicyEngine;

fn expression(value: &str) -> RestrictedExpression {
    RestrictedExpression::from_str(&format!("\"{}\"", value.replace('"', "\\\"")))
        .expect("valid Cedar string literal")
}

fn request_context(provenance: &str) -> Context {
    Context::from_pairs([("provenance".into(), expression(provenance))])
        .expect("valid Cedar request context")
}

fn resource_attributes(scheme: &str, path: &str) -> HashMap<String, RestrictedExpression> {
    HashMap::from([
        ("scheme".into(), expression(scheme)),
        ("path".into(), expression(path)),
        ("app".into(), expression("terminal")),
    ])
}

fn temporary_policy_dir() -> PathBuf {
    let nonce = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .expect("system clock is after epoch")
        .as_nanos();
    std::env::temp_dir().join(format!(
        "ultron-cedar-policy-{}-{nonce}",
        std::process::id()
    ))
}

#[test]
fn cedar_allow_deny_and_policy_hash_are_stable_and_content_bound() {
    let engine = PolicyEngine::embedded().expect("embedded policy loads");
    let allowed = engine
        .authorize(
            "echo.say",
            "internal://echo",
            resource_attributes("internal", "/tmp/echo"),
            request_context("user-typed"),
        )
        .expect("allow request evaluates");
    assert_eq!(allowed.decision(), Decision::Allow);

    let denied = engine
        .authorize(
            "file.write",
            "file:///tmp/ultron-test",
            resource_attributes("file", "/tmp/ultron-test"),
            request_context("remote-content"),
        )
        .expect("deny request evaluates");
    assert_eq!(denied.decision(), Decision::Deny);
    let reasons = denied
        .diagnostics()
        .reason()
        .map(ToString::to_string)
        .collect::<Vec<_>>();
    assert!(
        reasons.iter().any(|reason| engine.is_forbid_policy(reason)),
        "expected the remote-content forbid to be named in diagnostics, got {reasons:?}"
    );

    let path = temporary_policy_dir();
    fs::create_dir(&path).expect("create temporary policy directory");
    let policy_file = path.join("ultron-base.cedar");
    fs::write(&policy_file, include_bytes!("../../../policy/ultron-base.cedar"))
        .expect("write baseline policy");
    let first = PolicyEngine::from_directory(&path).expect("first policy load");
    let second = PolicyEngine::from_directory(&path).expect("second policy load");
    assert_eq!(first.policy_hash(), second.policy_hash());

    let mut changed = fs::read(&policy_file).expect("read baseline policy");
    let launch_comment = changed
        .windows(b"Launch".len())
        .position(|window| window == b"Launch")
        .expect("policy contains the launch comment");
    changed[launch_comment] = b'l';
    fs::write(&policy_file, changed).expect("write one-byte policy change");
    let changed = PolicyEngine::from_directory(&path).expect("changed policy load");
    assert_ne!(first.policy_hash(), changed.policy_hash());
    fs::remove_dir_all(path).expect("remove temporary policy directory");
}
