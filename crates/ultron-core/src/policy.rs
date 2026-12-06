use cedar_policy::{
    Authorizer, Context, Decision, Effect, Entities, Entity, EntityId, EntityTypeName, EntityUid,
    PolicySet, Request, RestrictedExpression, Response,
};
use crate::provenance::Provenance;
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;
use std::str::FromStr;

const EMBEDDED_POLICY_NAME: &str = "ultron-base.cedar";
const EMBEDDED_POLICY: &[u8] = include_bytes!("../../../policy/ultron-base.cedar");
const PRINCIPAL_TYPE: &str = "Ultron::Agent";
const PRINCIPAL_ID: &str = "orchestrator";
const ACTION_TYPE: &str = "Ultron::Action";
const RESOURCE_TYPE: &str = "Ultron::Resource";

#[derive(Debug)]
pub enum PolicyError {
    Io(std::io::Error),
    InvalidBundle(String),
    InvalidPolicy(String),
    InvalidRequest(String),
}

impl std::fmt::Display for PolicyError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(error) => write!(formatter, "policy bundle I/O error: {error}"),
            Self::InvalidBundle(error) => write!(formatter, "invalid policy bundle: {error}"),
            Self::InvalidPolicy(error) => write!(formatter, "invalid Cedar policy: {error}"),
            Self::InvalidRequest(error) => write!(formatter, "invalid Cedar request: {error}"),
        }
    }
}

impl std::error::Error for PolicyError {}

pub struct PolicyEngine {
    policies: PolicySet,
    policy_hash: [u8; 32],
    forbid_policy_ids: HashSet<String>,
}

impl PolicyEngine {
    pub fn embedded() -> Result<Self, PolicyError> {
        Self::from_files([(EMBEDDED_POLICY_NAME, EMBEDDED_POLICY)])
    }

    pub fn from_directory(directory: impl AsRef<Path>) -> Result<Self, PolicyError> {
        let mut files = Vec::new();
        for entry in fs::read_dir(directory).map_err(PolicyError::Io)? {
            let entry = entry.map_err(PolicyError::Io)?;
            let path = entry.path();
            if path.extension().is_some_and(|extension| extension == "cedar") {
                let name = path
                    .file_name()
                    .and_then(|name| name.to_str())
                    .ok_or_else(|| {
                        PolicyError::InvalidBundle("policy filename is not valid UTF-8".into())
                    })?
                    .to_owned();
                files.push((name, fs::read(path).map_err(PolicyError::Io)?));
            }
        }
        Self::from_files(files)
    }

    pub fn from_files<I, N, B>(files: I) -> Result<Self, PolicyError>
    where
        I: IntoIterator<Item = (N, B)>,
        N: Into<String>,
        B: AsRef<[u8]>,
    {
        let mut files = files
            .into_iter()
            .map(|(name, contents)| (name.into(), contents.as_ref().to_vec()))
            .collect::<Vec<_>>();
        if files.is_empty() {
            return Err(PolicyError::InvalidBundle(
                "bundle contains no .cedar files".into(),
            ));
        }
        if files.iter().any(|(name, _)| !name.ends_with(".cedar")) {
            return Err(PolicyError::InvalidBundle(
                "bundle contains a non-.cedar filename".into(),
            ));
        }
        files.sort_by(|left, right| left.0.cmp(&right.0));
        if files.windows(2).any(|pair| pair[0].0 == pair[1].0) {
            return Err(PolicyError::InvalidBundle(
                "bundle contains duplicate filenames".into(),
            ));
        }

        let mut digest = Sha256::new();
        let mut source = String::new();
        for (_, contents) in &files {
            let text = std::str::from_utf8(contents).map_err(|error| {
                PolicyError::InvalidBundle(format!("policy file is not UTF-8: {error}"))
            })?;
            digest.update(contents);
            source.push_str(text);
            source.push('\n');
        }
        let policies = PolicySet::from_str_with_depth_limit(&source, 64)
            .map_err(|error| PolicyError::InvalidPolicy(error.to_string()))?;
        let forbid_policy_ids = policies
            .policies()
            .filter(|policy| policy.effect() == Effect::Forbid)
            .map(|policy| policy.id().to_string())
            .collect();
        Ok(Self {
            policies,
            policy_hash: digest.finalize().into(),
            forbid_policy_ids,
        })
    }

    pub fn policy_hash(&self) -> &[u8; 32] {
        &self.policy_hash
    }

    pub fn is_forbid_policy(&self, policy_id: &str) -> bool {
        self.forbid_policy_ids.contains(policy_id)
    }

    pub fn authorize(
        &self,
        action_name: &str,
        resource_id: &str,
        resource_attributes: HashMap<String, RestrictedExpression>,
        context: Context,
    ) -> Result<Response, PolicyError> {
        let principal = entity_uid(PRINCIPAL_TYPE, PRINCIPAL_ID)?;
        let action = entity_uid(ACTION_TYPE, action_name)?;
        let resource = entity_uid(RESOURCE_TYPE, resource_id)?;

        let resource_entity = Entity::new(resource.clone(), resource_attributes, HashSet::new())
            .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?;
        // The resource entity must be in the entity store or `resource.path` resolves against
        // nothing and every `when` clause referring to it errors.
        let entities = Entities::from_entities(
            [
                Entity::with_uid(principal.clone()),
                Entity::with_uid(action.clone()),
                resource_entity,
            ],
            None,
        )
        .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?;

        let request = Request::new(principal, action, resource, context, None)
            .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?;

        Ok(Authorizer::new().is_authorized(&request, &self.policies, &entities))
    }
}

/// Context key the policy bundle reads to decide whether a resource is a credential path.
pub const CREDENTIAL_PATH_CONTEXT_KEY: &str = "is_credential_path";

/// Build a request context carrying both `provenance` and `is_credential_path`.
///
/// The policy bundle needs the second one because Cedar cannot test a string for the
/// presence of a substring: `path.contains(".ssh")` is an extension-function call that does
/// not exist, so at evaluation it errors, the rule does not apply, and a permit silently
/// becomes a denial (while a forbid silently stops forbidding). `like` expresses a prefix but
/// not an infix, so the infix test has to happen here, in Rust, where it is testable.
pub fn resource_context(provenance: Provenance, path: &str) -> Result<Context, PolicyError> {
    Ok(Context::from_pairs([
        (
            "provenance".to_string(),
            RestrictedExpression::from_str(&format!("\"{}\"", provenance.cedar_name()))
                .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?,
        ),
        (
            CREDENTIAL_PATH_CONTEXT_KEY.to_string(),
            RestrictedExpression::from_str(if is_credential_string(path) {
                "true"
            } else {
                "false"
            })
            .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?,
        ),
    ])
    .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?)
}

/// Is this path inside a credential directory?
///
/// Deliberately a substring test on the raw path: `.ssh` anywhere in the path is a credential,
/// including `/home/t/project/.ssh/`, `/home/t/../.ssh/id_ed25519`, and a path that only
/// becomes a credential path after `..` resolution. Erring toward "yes" is correct here
/// because every caller uses this to *narrow* permission.
pub fn is_credential_string(path: &str) -> bool {
    path.contains(".ssh") || path.contains(".gnupg")
}

pub fn decision_name(decision: Decision) -> &'static str {
    match decision {
        Decision::Allow => "ALLOW",
        Decision::Deny => "DENY",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::provenance::{Provenance, ProvenanceGate};

    /// The bundle must not use a Cedar construct that silently fails closed.
    ///
    /// Cedar has no string methods. `path.contains(".ssh")` and `path.startsWith("/home/")`
    /// are extension-function calls to functions that do not exist; the evaluator's
    /// `self.extensions.func(name)?` returns an error, an error in a `when` clause means the
    /// rule does not apply, and a permit that does not apply is a denial. That shipped once:
    /// every benign `file.read` was denied, and -- worse -- the credential *forbid* never
    /// fired either, so `file.read` of a private key from an `app-rendered` context was
    /// ALLOWED. This test fails if either operator comes back.
    #[test]
    fn the_bundle_uses_only_operators_that_actually_exist() {
        let bundle = std::str::from_utf8(EMBEDDED_POLICY).expect("bundle is UTF-8");
        // Ignore comments: the header documents the trap by naming the bad operators.
        let code: String = bundle
            .lines()
            .map(|line| match line.find("//") {
                Some(index) => &line[..index],
                None => line,
            })
            .collect::<Vec<_>>()
            .join("\n");
        for forbidden in [".startsWith(", ".endsWith(", ".matches(", ".contains("] {
            // `.contains(` is only wrong on a String; on a Set it is the documented operator.
            // Every use in this bundle is on `resource.path`, which is a String, so any
            // occurrence is the bug.
            assert!(
                !code.contains(&forbidden),
                "policy/ultron-base.cedar calls `{forbidden}`, which is not a Cedar operator \
                 on a String. It parses, then errors at evaluation, and an error in a `when` \
                 clause means the rule does not apply -- a permit silently denies and a forbid \
                 silently stops forbidding. Use `like` for a prefix and a context boolean \
                 (`is_credential_path`) for a substring test."
            );
        }
        // `in` over a set of *strings* is not membership either; it is the entity hierarchy.
        // The provenance test therefore has to be a disjunction of ==.
        assert!(
            !code.contains("context.provenance in ["),
            "`context.provenance in [...]` is an entity-hierarchy test, not set membership. \
             A String LHS is a type error. Write it as `context.provenance == ... || context.provenance == ...`."
        );
    }

    #[test]
    fn a_benign_read_is_permitted_and_a_credential_read_is_not() {
        let engine = PolicyEngine::embedded().expect("bundle parses");
        let attributes = crate::provenance::file_attributes("/home/tester/notes.txt").unwrap();
        let allowed = ProvenanceGate::evaluate(
            &engine,
            Provenance::UserTyped,
            "file.read",
            "/home/tester/notes.txt",
            attributes,
        )
        .expect("evaluation succeeds");
        assert!(
            allowed.is_allowed(),
            "a user-typed read under /home/ was denied; the bundle is over-restrictive"
        );

        let attributes = crate::provenance::file_attributes("/home/tester/.ssh/id_ed25519").unwrap();
        let denied = ProvenanceGate::evaluate(
            &engine,
            Provenance::AppRendered,
            "file.read",
            "/home/tester/.ssh/id_ed25519",
            attributes,
        )
        .expect("evaluation succeeds");
        assert!(
            !denied.is_allowed(),
            "an app-rendered read of a private key was ALLOWED. This is the failure mode the \
             `.contains()\" not a Cedar operator\" bug produced: the forbid never fired and the \
             permit did not apply, so the deny that remained was accidental and would vanish \
             the moment the permit was widened."
        );
    }

    #[test]
    fn credential_classification_covers_odd_paths() {
        // Every way a credential path can be written must classify as one.
        for path in [
            "/home/t/.ssh/id_rsa",
            "/home/t/project/.ssh/config",
            "/home/t/../.ssh/id_ed25519",
            "/home/t/.gnupg/private-keys-v1.d/x.key",
            "file:///home/t/.ssh/id_rsa",
        ] {
            assert!(is_credential_string(path), "{path} must classify as a credential path");
        }
        for path in ["/home/t/notes.txt", "/home/t/ssh-notes.md", "/etc/os-release"] {
            assert!(!is_credential_string(path), "{path} must not classify as a credential path");
        }
    }
}

fn entity_uid(type_name: &str, id: &str) -> Result<EntityUid, PolicyError> {
    let type_name = EntityTypeName::from_str(type_name)
        .map_err(|error| PolicyError::InvalidRequest(error.to_string()))?;
    Ok(EntityUid::from_type_name_and_id(
        type_name,
        EntityId::new(id),
    ))
}
