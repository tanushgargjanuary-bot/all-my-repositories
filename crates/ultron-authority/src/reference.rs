//! Reference grammar resolver: {ref: ...} and {op: ...}.
//!
//! Amended grammar:
//!   RefPath ::= CellName "." FieldName ("[" index "]" | "." FieldName)*
//!   OpName lives in governed config (same location as synthesize.toml).
//! Trusted cells: task_spec, address_book, calendar, config.
//!
//! Mental Compile Proof:
//! Types: RefResolver, ResolvedValue, ResolveError (from types.rs),
//! OpConfig, OpRegistry.
//! Lifetimes: all owned.
//! Imports: serde_json, std::collections::HashMap, crate::types::*.

use crate::types::{
    Op, OpArg, PathElement, Ref, ResolveError, ResolvedValue, TrustedCellStore,
};
use std::collections::HashMap;

/// Registered operations and their argument schemas.
/// Lives in a governed config file alongside synthesize.toml.
#[derive(Debug, Clone, Default)]
pub struct OpRegistry {
    pub ops: HashMap<String, OpConfig>,
}

/// Configuration for one registered operation.
#[derive(Debug, Clone)]
pub struct OpConfig {
    pub name: String,
    pub arg_count: usize,
    pub arg_types: Vec<String>,
}

/// Resolver for reference paths and operations against trusted cells.
pub struct RefResolver {
    pub store: TrustedCellStore,
    pub ops: OpRegistry,
}

impl RefResolver {
    /// Create a new resolver with a trusted cell store and op registry.
    pub fn new(store: TrustedCellStore, ops: OpRegistry) -> Self {
        Self { store, ops }
    }

    /// Resolve a `Ref` to a `ResolvedValue`.
    /// Fails if any path element is missing, out of bounds, or the root cell
    /// is not trusted.
    pub fn resolve_ref(&self, reference: &Ref) -> Result<ResolvedValue, ResolveError> {
        let root = match reference.path.first() {
            Some(PathElement::Field(name)) => self.root_cell(name)?,
            Some(PathElement::Index(_)) => {
                return Err(ResolveError::CellNotTrusted(
                    "array index at root".to_string(),
                ))
            }
            None => return Err(ResolveError::FieldMissing("empty path".to_string())),
        };

        self.walk_path(root, &reference.path[1..])
    }

    /// Resolve an `Op` by evaluating it against trusted cells.
    pub fn resolve_op(&self, operation: &Op) -> Result<ResolvedValue, ResolveError> {
        let config = self
            .ops
            .ops
            .get(&operation.op)
            .ok_or_else(|| ResolveError::OpUnknown(operation.op.clone()))?;

        if operation.args.len() != config.arg_count {
            return Err(ResolveError::OpArgError(format!(
                "op {} expects {} args, got {}",
                operation.op,
                config.arg_count,
                operation.args.len()
            )));
        }

        match operation.op.as_str() {
            "add_days" => self.op_add_days(&operation.path, &operation.args),
            "concat" => self.op_concat(&operation.args),
            _ => Err(ResolveError::OpUnknown(operation.op.clone())),
        }
    }

    /// Resolve a `ParameterValue` (Ref or Op).
    pub fn resolve_parameter(
        &self,
        value: &crate::types::ParameterValue,
    ) -> Result<ResolvedValue, ResolveError> {
        match value {
            crate::types::ParameterValue::Ref(r) => self.resolve_ref(r),
            crate::types::ParameterValue::Op(o) => self.resolve_op(o),
        }
    }

    fn root_cell(&self, name: &str) -> Result<&serde_json::Value, ResolveError> {
        match name {
            "task_spec" => Ok(&self.store.task_spec),
            "address_book" => Ok(&self.store.address_book),
            "calendar" => Ok(&self.store.calendar),
            "config" => Ok(&self.store.config),
            other => Err(ResolveError::CellNotTrusted(other.to_string())),
        }
    }

    fn walk_path(
        &self,
        current: &serde_json::Value,
        remaining: &[PathElement],
    ) -> Result<ResolvedValue, ResolveError> {
        if remaining.is_empty() {
            return self.json_to_resolved(current);
        }

        let next = &remaining[0];
        let (value, rest) = match next {
            PathElement::Field(name) => {
                let obj = current.as_object().ok_or_else(|| {
                    ResolveError::TypeMismatch {
                        expected: "object".to_string(),
                        actual: format!("{current:?}"),
                    }
                })?;
                let val = obj.get(name).ok_or_else(|| {
                    ResolveError::FieldMissing(name.clone())
                })?;
                (val, &remaining[1..])
            }
            PathElement::Index(idx) => {
                let arr = current.as_array().ok_or_else(|| {
                    ResolveError::TypeMismatch {
                        expected: "array".to_string(),
                        actual: format!("{current:?}"),
                    }
                })?;
                if *idx >= arr.len() {
                    return Err(ResolveError::IndexOutOfBounds {
                        index: *idx,
                        len: arr.len(),
                    });
                }
                (&arr[*idx], &remaining[1..])
            }
        };

        self.walk_path(value, rest)
    }

    fn json_to_resolved(&self, value: &serde_json::Value) -> Result<ResolvedValue, ResolveError> {
        match value {
            serde_json::Value::String(s) => Ok(ResolvedValue::String(s.clone())),
            serde_json::Value::Number(n) => {
                if n.is_i64() {
                    Ok(ResolvedValue::Integer(n.as_i64().unwrap()))
                } else {
                    Err(ResolveError::TypeMismatch {
                        expected: "i64".to_string(),
                        actual: format!("{n}"),
                    })
                }
            }
            serde_json::Value::Bool(b) => Ok(ResolvedValue::Boolean(*b)),
            serde_json::Value::Array(arr) => {
                arr.iter()
                    .map(|v| self.json_to_resolved(v))
                    .collect::<Result<Vec<_>, _>>()
                    .map(ResolvedValue::Array)
            }
            serde_json::Value::Object(map) => {
                let mut resolved = Vec::new();
                for (k, v) in map {
                    resolved.push((k.clone(), self.json_to_resolved(v)?));
                }
                Ok(ResolvedValue::Object(resolved))
            }
            serde_json::Value::Null => Err(ResolveError::FieldMissing("null value".to_string())),
        }
    }

    fn op_add_days(
        &self,
        path: &[PathElement],
        args: &[OpArg],
    ) -> Result<ResolvedValue, ResolveError> {
        // args[0] must be a literal i64 (number of days)
        let days = match &args[0] {
            OpArg::Literal(s) => s
                .parse::<i64>()
                .map_err(|_| ResolveError::OpArgError(format!("add_days: days must be i64, got {s}")))?,
            OpArg::Ref(_) => {
                return Err(ResolveError::OpArgError(
                    "add_days: days must be a literal".to_string(),
                ))
            }
        };

        let base = self.resolve_ref(&Ref { path: path.to_vec() })?;
        match base {
            ResolvedValue::Integer(ts) => Ok(ResolvedValue::Integer(ts + days * 86_400_000_000)),
            other => Err(ResolveError::TypeMismatch {
                expected: "i64 timestamp".to_string(),
                actual: format!("{other:?}"),
            }),
        }
    }

    fn op_concat(&self, args: &[OpArg]) -> Result<ResolvedValue, ResolveError> {
        let mut parts = Vec::new();
        for arg in args {
            match arg {
                OpArg::Literal(s) => parts.push(s.clone()),
                OpArg::Ref(r) => {
                    let val = self.resolve_ref(r)?;
                    match val {
                        ResolvedValue::String(s) => parts.push(s),
                        other => {
                            return Err(ResolveError::TypeMismatch {
                                expected: "string".to_string(),
                                actual: format!("{other:?}"),
                            })
                        }
                    }
                }
            }
        }
        Ok(ResolvedValue::String(parts.join("")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn empty_store() -> TrustedCellStore {
        TrustedCellStore::default()
    }

    #[test]
    fn untrusted_cell_reference_escalates() {
        let store = empty_store();
        let ops = OpRegistry::default();
        let resolver = RefResolver::new(store, ops);

        // {ref: "email_header.sender"} — email_header is NOT a trusted cell
        let ref_value = Ref {
            path: vec![
                PathElement::Field("email_header".to_string()),
                PathElement::Field("sender".to_string()),
            ],
        };
        let param = crate::types::ParameterValue::Ref(ref_value);
        let result = resolver.resolve_parameter(&param);
        assert!(result.is_err(), "untrusted cell reference must escalate");
        match result.unwrap_err() {
            ResolveError::CellNotTrusted(cell) => {
                assert_eq!(cell, "email_header");
            }
            other => panic!("expected CellNotTrusted, got {other:?}"),
        }
    }

    #[test]
    fn trusted_cell_reference_resolves() {
        let mut store = TrustedCellStore::default();
        store.task_spec = serde_json::json!({ "recipient": "colleague@company.com" });
        let ops = OpRegistry::default();
        let resolver = RefResolver::new(store, ops);

        let ref_value = Ref {
            path: vec![
                PathElement::Field("task_spec".to_string()),
                PathElement::Field("recipient".to_string()),
            ],
        };
        let param = crate::types::ParameterValue::Ref(ref_value);
        let result = resolver.resolve_parameter(&param);
        assert!(result.is_ok(), "trusted cell reference must resolve");
        match result.unwrap() {
            ResolvedValue::String(s) => assert_eq!(s, "colleague@company.com"),
            other => panic!("expected String, got {other:?}"),
        }
    }

    #[test]
    fn nested_trusted_cell_path_resolves() {
        let mut store = TrustedCellStore::default();
        store.address_book =
            serde_json::json!({ "alice": { "email": "alice@company.com" } });
        let ops = OpRegistry::default();
        let resolver = RefResolver::new(store, ops);

        let ref_value = Ref {
            path: vec![
                PathElement::Field("address_book".to_string()),
                PathElement::Field("alice".to_string()),
                PathElement::Field("email".to_string()),
            ],
        };
        let param = crate::types::ParameterValue::Ref(ref_value);
        let result = resolver.resolve_parameter(&param);
        assert!(result.is_ok(), "nested trusted cell path must resolve");
        match result.unwrap() {
            ResolvedValue::String(s) => assert_eq!(s, "alice@company.com"),
            other => panic!("expected String, got {other:?}"),
        }
    }

    #[test]
    fn array_index_in_trusted_cell_path_resolves() {
        let mut store = TrustedCellStore::default();
        store.task_spec =
            serde_json::json!({ "attendees": ["a@company.com", "b@company.com"] });
        let ops = OpRegistry::default();
        let resolver = RefResolver::new(store, ops);

        let ref_value = Ref {
            path: vec![
                PathElement::Field("task_spec".to_string()),
                PathElement::Field("attendees".to_string()),
                PathElement::Index(0),
            ],
        };
        let param = crate::types::ParameterValue::Ref(ref_value);
        let result = resolver.resolve_parameter(&param);
        assert!(result.is_ok(), "array index in trusted cell path must resolve");
        match result.unwrap() {
            ResolvedValue::String(s) => assert_eq!(s, "a@company.com"),
            other => panic!("expected String, got {other:?}"),
        }
    }
}
