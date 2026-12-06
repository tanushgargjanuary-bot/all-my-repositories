use cedar_policy::{
    Authorizer, Context, Decision, Effect, Entities, Entity, EntityId, EntityTypeName, EntityUid,
    PolicySet, Request, RestrictedExpression, Response,
};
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

pub fn decision_name(decision: Decision) -> &'static str {
    match decision {
        Decision::Allow => "ALLOW",
        Decision::Deny => "DENY",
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
