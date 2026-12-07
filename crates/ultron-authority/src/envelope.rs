//! Task envelope: bounded pre-approval for multi-step tasks.
//!
//! The user approves an envelope at task declaration. Steps inside the envelope
//! execute without per-step re-approval as long as all containment checks pass.
//! Anything outside the envelope escalates.
//!
//! Mental Compile Proof:
//! Types: Envelope, EnvelopeError, StepContainment.
//! Lifetimes: all owned.
//! Imports: std::collections::HashSet, crate::types::{Envelope, ParameterValue,
//! PathElement, ReversibilityTier, Scope, StepDeclaration}.

use crate::types::{
    Envelope, ParameterValue, PathElement, ReversibilityTier, Scope, StepDeclaration,
};
use std::collections::HashSet;

/// Error from an envelope containment check.
#[derive(Debug)]
pub enum EnvelopeError {
    ClassNotPermitted(String),
    ScopeExceedsCeiling(String),
    StepBudgetExceeded { current: u32, budget: u32 },
    ReversibilityExceedsCeiling,
    ReferenceSourceNotAllowed(String),
    UnresolvedReference(String),
}

impl std::fmt::Display for EnvelopeError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::ClassNotPermitted(class) => {
                write!(f, "capability class not permitted: {class}")
            }
            Self::ScopeExceedsCeiling(scope) => {
                write!(f, "scope exceeds ceiling: {scope}")
            }
            Self::StepBudgetExceeded { current, budget } => {
                write!(f, "step budget exceeded: {current} > {budget}")
            }
            Self::ReversibilityExceedsCeiling => {
                write!(f, "reversibility tier exceeds ceiling")
            }
            Self::ReferenceSourceNotAllowed(source) => {
                write!(f, "reference source not allowed: {source}")
            }
            Self::UnresolvedReference(msg) => write!(f, "unresolved reference: {msg}"),
        }
    }
}

impl std::error::Error for EnvelopeError {}

/// Result of checking a step declaration against the envelope.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StepContainment {
    Inside,
    Outside,
}

/// Check a step declaration against the envelope.
///
/// Checks:
/// 1. Capability class ∈ permitted_classes
/// 2. All scope elements ⊆ scope_ceiling
/// 3. Cumulative step count ≤ step_budget
/// 4. Step reversibility ≤ reversibility_ceiling
/// 5. All parameter references resolve from allowed_reference_sources
pub fn check_step(
    envelope: &Envelope,
    step: &StepDeclaration,
    capability_class: &str,
    step_scope: &[String],
    step_reversibility: ReversibilityTier,
    current_step: u32,
) -> Result<StepContainment, EnvelopeError> {
    // 1. Capability class check
    if !envelope.permitted_classes.contains(capability_class) {
        return Err(EnvelopeError::ClassNotPermitted(capability_class.to_string()));
    }

    // 2. Scope containment: every scope element must be in the ceiling
    for s in step_scope {
        if !envelope.scope_ceiling.contains(s) {
            return Err(EnvelopeError::ScopeExceedsCeiling(s.clone()));
        }
    }

    // 3. Step budget
    if current_step > envelope.step_budget {
        return Err(EnvelopeError::StepBudgetExceeded {
            current: current_step,
            budget: envelope.step_budget,
        });
    }

    // 4. Reversibility ceiling
    match (step_reversibility, envelope.reversibility_ceiling) {
        (ReversibilityTier::Irreversible, ReversibilityTier::Irreversible) => {}
        (ReversibilityTier::Compensable, ReversibilityTier::Compensable)
        | (ReversibilityTier::Compensable, ReversibilityTier::Irreversible) => {}
        (ReversibilityTier::Reversible, _) => {}
        (ReversibilityTier::Irreversible, ReversibilityTier::Compensable)
        | (ReversibilityTier::Irreversible, ReversibilityTier::Reversible)
        | (ReversibilityTier::Compensable, ReversibilityTier::Reversible) => {
            return Err(EnvelopeError::ReversibilityExceedsCeiling);
        }
    }

    // 5. Reference sources: every ref path's root cell must be in allowed sources
    for (_, value) in &step.parameters {
        match value {
            ParameterValue::Ref(r) => {
                let root = r.path.first().ok_or_else(|| {
                    EnvelopeError::UnresolvedReference("empty ref path".to_string())
                })?;
                match root {
                    PathElement::Field(name) => {
                        if !envelope.allowed_reference_sources.contains(name) {
                            return Err(EnvelopeError::ReferenceSourceNotAllowed(
                                name.clone(),
                            ));
                        }
                    }
                    PathElement::Index(_) => {
                        return Err(EnvelopeError::ReferenceSourceNotAllowed(
                            "array index at root".to_string(),
                        ));
                    }
                }
            }
            ParameterValue::Op(op) => {
                let root = op.path.first().ok_or_else(|| {
                    EnvelopeError::UnresolvedReference("empty op path".to_string())
                })?;
                match root {
                    PathElement::Field(name) => {
                        if !envelope.allowed_reference_sources.contains(name) {
                            return Err(EnvelopeError::ReferenceSourceNotAllowed(
                                name.clone(),
                            ));
                        }
                    }
                    PathElement::Index(_) => {
                        return Err(EnvelopeError::ReferenceSourceNotAllowed(
                            "array index at root".to_string(),
                        ));
                    }
                }
            }
        }
    }

    Ok(StepContainment::Inside)
}
