//! Authority plane — deterministic authorization substrate.
//!
//! Separate process from agents. Every action requires an unforgeable capability
//! reference synthesized from a declarative table. The model never evaluates its
//! own authorization.
//!
//! Modules:
//!   types    — core types (CapabilitySet, Scope, Ref, Op, Envelope, etc.)
//!   synthesize — intent→capability mapping from synthesize.toml
//!   reference  — {ref} and {op} resolver against trusted cells
//!   envelope   — bounded pre-approval containment check
//!   config     — configuration loading and validation
//!
//! Mental Compile Proof:
//! Types: AuthorityPlane, AuthorityError.
//! Lifetimes: all owned.
//! Imports: crate::config::AuthorityConfig, crate::envelope::{check_step,
//! Envelope, StepContainment}, crate::reference::RefResolver,
//! crate::synthesize::{SchemaStore, SynthesizeTable}, crate::types::*.

pub mod config;
pub mod envelope;
pub mod reference;
pub mod synthesize;
pub mod types;

use crate::config::AuthorityConfig;
use crate::envelope::{check_step, Envelope, StepContainment};
use crate::reference::RefResolver;
use crate::synthesize::{SchemaStore, SynthesizeTable};
use crate::types::{
    CapabilitySet, ParameterValue, ReversibilityTier, StepDeclaration,
};

/// Error from the authority plane.
#[derive(Debug)]
pub enum AuthorityError {
    Config(crate::config::ConfigError),
    Synthesize(crate::synthesize::SynthesizeError),
    Resolve(crate::types::ResolveError),
    Envelope(crate::envelope::EnvelopeError),
    UnknownIntent(String),
}

impl std::fmt::Display for AuthorityError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Config(e) => write!(f, "config error: {e}"),
            Self::Synthesize(e) => write!(f, "synthesize error: {e}"),
            Self::Resolve(e) => write!(f, "resolve error: {e}"),
            Self::Envelope(e) => write!(f, "envelope error: {e}"),
            Self::UnknownIntent(intent) => write!(f, "unknown intent: {intent}"),
        }
    }
}

impl std::error::Error for AuthorityError {}

impl From<crate::config::ConfigError> for AuthorityError {
    fn from(e: crate::config::ConfigError) -> Self {
        Self::Config(e)
    }
}

impl From<crate::synthesize::SynthesizeError> for AuthorityError {
    fn from(e: crate::synthesize::SynthesizeError) -> Self {
        Self::Synthesize(e)
    }
}

impl From<crate::types::ResolveError> for AuthorityError {
    fn from(e: crate::types::ResolveError) -> Self {
        Self::Resolve(e)
    }
}

impl From<crate::envelope::EnvelopeError> for AuthorityError {
    fn from(e: crate::envelope::EnvelopeError) -> Self {
        Self::Envelope(e)
    }
}

/// The authority plane: deterministic authorization substrate.
///
/// Holds the synthesize table, reference resolver, and current envelope.
/// All authorization decisions go through this type.
pub struct AuthorityPlane {
    pub config: AuthorityConfig,
    pub resolver: RefResolver,
    pub envelope: Option<Envelope>,
}

impl AuthorityPlane {
    /// Create a new authority plane from configuration.
    pub fn new(config: AuthorityConfig) -> Self {
        let resolver = RefResolver::new(
            crate::types::TrustedCellStore::default(),
            config.ops.clone(),
        );
        Self {
            config,
            resolver,
            envelope: None,
        }
    }

    /// Load the synthesize table from the config directory.
    pub fn load_synthesize(&mut self, dir: &std::path::Path) -> Result<(), AuthorityError> {
        let synthesize =
            SynthesizeTable::load(dir, &self.config.schema_store)
                .map_err(AuthorityError::Synthesize)?;
        self.config.synthesize = synthesize;
        Ok(())
    }

    /// Set the task envelope. Steps inside the envelope execute without
    /// per-step re-approval as long as containment checks pass.
    pub fn set_envelope(&mut self, envelope: Envelope) {
        self.envelope = Some(envelope);
    }

    /// Set a trusted cell value. Called by the operator to populate
    /// task_spec, address_book, calendar, or config.
    pub fn set_cell(
        &mut self,
        cell: &str,
        value: serde_json::Value,
    ) -> Result<(), AuthorityError> {
        match cell {
            "task_spec" => self.resolver.store.task_spec = value,
            "address_book" => self.resolver.store.address_book = value,
            "calendar" => self.resolver.store.calendar = value,
            "config" => self.resolver.store.config = value,
            other => {
                return Err(AuthorityError::UnknownIntent(format!(
                    "unknown cell: {other}"
                )));
            }
        }
        Ok(())
    }

    /// Synthesize capabilities for an intent declaration.
    /// Returns the capability set if the intent is known.
    pub fn synthesize(&self, intent: &str) -> Result<CapabilitySet, AuthorityError> {
        self.config.synthesize.synthesize(intent).map_err(AuthorityError::Synthesize)
    }

    /// Resolve a parameter value against trusted cells.
    /// Returns the resolved value, or an error if resolution fails (escalation).
    pub fn resolve_parameter(
        &self,
        value: &ParameterValue,
    ) -> Result<crate::types::ResolvedValue, AuthorityError> {
        self.resolver
            .resolve_parameter(value)
            .map_err(AuthorityError::Resolve)
    }

    /// Check a step declaration against the current envelope.
    /// Returns Inside if the step is covered, Outside if it escalates.
    pub fn check_envelope(
        &self,
        step: &StepDeclaration,
        capability_class: &str,
        step_scope: &[String],
        step_reversibility: ReversibilityTier,
        current_step: u32,
    ) -> Result<StepContainment, AuthorityError> {
        let envelope = self
            .envelope
            .as_ref()
            .ok_or_else(|| AuthorityError::Envelope(crate::envelope::EnvelopeError::UnresolvedReference(
                "no envelope set".to_string(),
            )))?;
        check_step(
            envelope,
            step,
            capability_class,
            step_scope,
            step_reversibility,
            current_step,
        )
        .map_err(AuthorityError::Envelope)
    }
}

impl Default for AuthorityPlane {
    fn default() -> Self {
        Self::new(AuthorityConfig {
            synthesize: SynthesizeTable::default(),
            ops: crate::reference::OpRegistry::default(),
            schema_store: SchemaStore::default(),
        })
    }
}
