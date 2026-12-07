//! Core types for the authority plane.
//!
//! Mental Compile Proof:
//! Types: CapabilitySet, Capability, Scope, ReversibilityTier, ParameterValue,
//! Ref, PathElement, Op, OpArg, TrustedCellStore, Envelope, ResolvedValue,
//! ResolveError, StepDeclaration, TaintStatus.
//! Lifetimes: all owned ('static where referenced from config).
//! Imports: serde::{Deserialize, Serialize}, std::collections::HashSet,
//! std::fmt, std::hash::{Hash, Hasher}.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fmt;

/// A set of capabilities issued for one step declaration.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CapabilitySet {
    pub items: Vec<Capability>,
}

/// One capability: what action, on what scope, under what reversibility tier,
/// validated by which argument schema.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Capability {
    pub class: String,
    pub scope: Scope,
    pub argument_schema: String,
    pub reversibility: ReversibilityTier,
}

/// Scope of a capability: an enumerated set of concrete resource identifiers.
/// No ambient scope. No `All`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum Scope {
    ExactSet(Vec<String>),
    Singleton(String),
}

/// Reversibility tier for an effect.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ReversibilityTier {
    Reversible,
    Compensable,
    Irreversible,
}

/// A parameter value emitted by the model: either a reference to a trusted cell,
/// or a deterministic operation over references.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ParameterValue {
    Ref(Ref),
    Op(Op),
}

/// A reference to a trusted cell: `task_spec.recipient`, `address_book.alice.email`, etc.
/// Path is a sequence of field names and optional array indices.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Ref {
    pub path: Vec<PathElement>,
}

/// One element in a reference path: a field name or an array index.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum PathElement {
    Field(String),
    Index(usize),
}

/// A deterministic operation over references: `{op: "add_days", ref: "task_spec.now", n: 3}`.
/// Evaluated in a sandboxed resolver. The op name and its arguments are governed by
/// a separate config file (same location and governance as synthesize.toml).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Op {
    pub op: String,
    pub path: Vec<PathElement>,
    pub args: Vec<OpArg>,
}

/// One argument to an operation.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum OpArg {
    Literal(String),
    Ref(Box<Ref>),
}

/// Trusted cells available to the reference resolver.
/// Only these four sources may supply security-relevant parameters.
#[derive(Debug, Clone, Default)]
pub struct TrustedCellStore {
    pub task_spec: serde_json::Value,
    pub address_book: serde_json::Value,
    pub calendar: serde_json::Value,
    pub config: serde_json::Value,
}

/// The task envelope: pre-approved capability classes, scope ceiling, step budget,
/// reversibility ceiling, allowed reference sources.
#[derive(Debug, Clone)]
pub struct Envelope {
    pub permitted_classes: HashSet<String>,
    pub scope_ceiling: Vec<String>,
    pub step_budget: u32,
    pub reversibility_ceiling: ReversibilityTier,
    pub allowed_reference_sources: HashSet<String>,
}

/// Result of resolving a parameter value against the trusted cell store.
/// Uses Vec<(String, ResolvedValue)> instead of serde_json::Map so all derive
/// traits work without requiring custom impls.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ResolvedValue {
    String(String),
    Integer(i64),
    Boolean(bool),
    Array(Vec<ResolvedValue>),
    Object(Vec<(String, ResolvedValue)>),
}

/// Error from the reference resolver.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ResolveError {
    CellNotTrusted(String),
    FieldMissing(String),
    IndexOutOfBounds { index: usize, len: usize },
    TypeMismatch { expected: String, actual: String },
    OpUnknown(String),
    OpArgError(String),
}

/// One step declaration emitted by the model, with parameter values as references.
/// parameters is a Vec of (key, value) pairs so Debug/Clone/Serialize/Deserialize
/// derive cleanly (serde_json::Map<String, ParameterValue> does not derive).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StepDeclaration {
    pub intent: String,
    pub parameters: Vec<(String, ParameterValue)>,
    pub taint_status: TaintStatus,
}

/// Whether a step declaration traces to untrusted context.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TaintStatus {
    Trusted,
    Untrusted,
}

impl fmt::Display for ResolveError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::CellNotTrusted(cell) => write!(f, "cell not trusted: {cell}"),
            Self::FieldMissing(path) => write!(f, "field missing: {path}"),
            Self::IndexOutOfBounds { index, len } => {
                write!(f, "index {index} out of bounds (len {len})")
            }
            Self::TypeMismatch { expected, actual } => {
                write!(f, "type mismatch: expected {expected}, got {actual}")
            }
            Self::OpUnknown(op) => write!(f, "unknown op: {op}"),
            Self::OpArgError(msg) => write!(f, "op argument error: {msg}"),
        }
    }
}

impl std::error::Error for ResolveError {}
