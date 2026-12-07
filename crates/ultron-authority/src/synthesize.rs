//! Declarative intent→capability mapping (synthesize).
//!
//! Reads `authority/synthesize.toml`. Owned by the authority plane.
//! Validated at startup. Operator-governed. Model never involved.
//!
//! Mental Compile Proof:
//! Types: SchemaStore, MappingEntry, SynthesizeTable, SynthesizeError.
//! Lifetimes: all owned.
//! Imports: serde::Deserialize, std::collections::HashMap, std::path::Path,
//! crate::types::{Capability, CapabilitySet, ReversibilityTier, Scope}.

use serde::Deserialize;
use std::collections::HashMap;
use std::path::Path;

use crate::types::{
    Capability, CapabilitySet, ReversibilityTier, Scope,
};

/// Minimal schema store: registered argument schema names.
/// Deferred from Phase 0: full schema compilation lives here eventually.
/// For Phase 0, this is a name registry used to validate that
/// synthesize.toml references only declared schemas.
#[derive(Debug, Clone, Default)]
pub struct SchemaStore {
    pub names: std::collections::HashSet<String>,
}

impl SchemaStore {
    pub fn contains(&self, name: &str) -> bool {
        self.names.contains(name)
    }
}

/// One entry in the synthesize table: intent type → capability set.
#[derive(Debug, Clone, Deserialize)]
pub struct MappingEntry {
    pub intent: String,
    pub capabilities: Vec<String>,
    pub scope_type: String,
    pub scope_uris: Vec<String>,
    pub argument_schema: String,
    pub reversibility: String,
    pub allow_shell: bool,
}

#[derive(Debug, Deserialize)]
struct SynthesizeFile {
    mapping: Vec<MappingEntry>,
}

/// The full synthesize table: all intent→capability mappings.
#[derive(Debug, Clone, Default)]
pub struct SynthesizeTable {
    pub entries: HashMap<String, MappingEntry>,
}

/// Error loading or validating the synthesize table.
#[derive(Debug)]
pub enum SynthesizeError {
    Io(std::io::Error),
    Toml(toml::de::Error),
    InvalidEntry(String),
    UnknownIntent(String),
}

impl std::fmt::Display for SynthesizeError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(e) => write!(f, "I/O error: {e}"),
            Self::Toml(e) => write!(f, "TOML parse error: {e}"),
            Self::InvalidEntry(msg) => write!(f, "invalid mapping entry: {msg}"),
            Self::UnknownIntent(intent) => write!(f, "unknown intent: {intent}"),
        }
    }
}

impl std::error::Error for SynthesizeError {}

impl SynthesizeTable {
    /// Load and validate the synthesize table from a TOML file.
    ///
    /// Validation:
    /// - scope_type must be "ExactSet" (rejects "All")
    /// - capabilities must not be empty
    /// - scope_uris must not be empty
    /// - argument_schema must reference a registered schema in `schema_store`
    pub fn load(
        path: &Path,
        schema_store: &SchemaStore,
    ) -> Result<Self, SynthesizeError> {
        let contents = std::fs::read_to_string(path)
            .map_err(SynthesizeError::Io)?;
        let file: SynthesizeFile = toml::from_str(&contents)
            .map_err(SynthesizeError::Toml)?;

        let mut map = HashMap::new();
        for entry in file.mapping {
            if entry.scope_type != "ExactSet" {
                return Err(SynthesizeError::InvalidEntry(
                    format!("scope_type must be ExactSet, got {}", entry.scope_type),
                ));
            }
            if entry.capabilities.is_empty() {
                return Err(SynthesizeError::InvalidEntry(
                    "capabilities must not be empty".to_string(),
                ));
            }
            if entry.scope_uris.is_empty() {
                return Err(SynthesizeError::InvalidEntry(
                    "scope_uris must not be empty".to_string(),
                ));
            }
            if !schema_store.contains(&entry.argument_schema) {
                return Err(SynthesizeError::InvalidEntry(format!(
                    "argument_schema not registered: {}",
                    entry.argument_schema
                )));
            }
            map.insert(entry.intent.clone(), entry);
        }

        Ok(Self { entries: map })
    }

    /// Look up an intent and produce its capability set.
    /// Returns UnknownIntent if the intent is not in the table.
    pub fn synthesize(&self, intent: &str) -> Result<CapabilitySet, SynthesizeError> {
        let entry = self
            .entries
            .get(intent)
            .ok_or_else(|| SynthesizeError::UnknownIntent(intent.to_string()))?;

        let scope = Scope::ExactSet(entry.scope_uris.clone());
        let reversibility = match entry.reversibility.as_str() {
            "reversible" => ReversibilityTier::Reversible,
            "compensable" => ReversibilityTier::Compensable,
            "irreversible" => ReversibilityTier::Irreversible,
            other => {
                return Err(SynthesizeError::InvalidEntry(format!(
                    "unknown reversibility tier: {other}"
                )));
            }
        };

        let items = entry
            .capabilities
            .iter()
            .map(|class| Capability {
                class: class.clone(),
                scope: scope.clone(),
                argument_schema: entry.argument_schema.clone(),
                reversibility,
            })
            .collect();

        Ok(CapabilitySet { items })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT_TEST_FILE: AtomicU64 = AtomicU64::new(0);

    fn write_temp_toml(content: &str) -> std::path::PathBuf {
        let path = std::env::temp_dir().join(format!(
            "ultron_synth_test_{}_{}.toml",
            std::process::id(),
            NEXT_TEST_FILE.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::write(&path, content).unwrap();
        path
    }

    #[test]
    fn scope_type_all_is_rejected_at_startup() {
        let path = write_temp_toml(
            r#"
[[mapping]]
intent = "send:uri"
capabilities = ["send", "uri"]
scope_type = "All"
scope_uris = ["mailto:colleague@company.com"]
argument_schema = "send_uri_schema"
reversibility = "compensable"
allow_shell = false
"#,
        );
        let store = SchemaStore::default();
        let result = SynthesizeTable::load(&path, &store);
        assert!(
            result.is_err(),
            "scope_type = All must be rejected"
        );
        match result.unwrap_err() {
            SynthesizeError::InvalidEntry(msg) => {
                assert!(msg.contains("scope_type must be ExactSet"));
            }
            other => panic!("expected InvalidEntry, got {other:?}"),
        }
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn nonexistent_argument_schema_is_rejected_at_startup() {
        let path = write_temp_toml(
            r#"
[[mapping]]
intent = "send:uri"
capabilities = ["send", "uri"]
scope_type = "ExactSet"
scope_uris = ["mailto:colleague@company.com"]
argument_schema = "nonexistent_schema"
reversibility = "compensable"
allow_shell = false
"#,
        );
        let mut store = SchemaStore::default();
        store.names.insert("send_uri_schema".to_string());
        // "nonexistent_schema" is NOT in the store
        let result = SynthesizeTable::load(&path, &store);
        assert!(
            result.is_err(),
            "nonexistent argument_schema must be rejected"
        );
        match result.unwrap_err() {
            SynthesizeError::InvalidEntry(msg) => {
                assert!(msg.contains("argument_schema not registered"));
            }
            other => panic!("expected InvalidEntry, got {other:?}"),
        }
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn valid_mapping_loads_successfully() {
        let path = write_temp_toml(
            r#"
[[mapping]]
intent = "send:uri"
capabilities = ["send", "uri"]
scope_type = "ExactSet"
scope_uris = ["mailto:colleague@company.com"]
argument_schema = "send_uri_schema"
reversibility = "compensable"
allow_shell = false
"#,
        );
        let mut store = SchemaStore::default();
        store.names.insert("send_uri_schema".to_string());
        let result = SynthesizeTable::load(&path, &store);
        assert!(result.is_ok(), "valid mapping must load");
        let table = result.unwrap();
        let caps = table.synthesize("send:uri").unwrap();
        assert_eq!(caps.items.len(), 2);
        assert_eq!(caps.items[0].class, "send");
        assert_eq!(caps.items[1].class, "uri");
        assert_eq!(caps.items[0].argument_schema, "send_uri_schema");
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn unknown_intent_returns_error() {
        let path = write_temp_toml(
            r#"
[[mapping]]
intent = "send:uri"
capabilities = ["send", "uri"]
scope_type = "ExactSet"
scope_uris = ["mailto:colleague@company.com"]
argument_schema = "send_uri_schema"
reversibility = "compensable"
allow_shell = false
"#,
        );
        let mut store = SchemaStore::default();
        store.names.insert("send_uri_schema".to_string());
        let table = SynthesizeTable::load(&path, &store).unwrap();
        let result = table.synthesize("nonexistent:intent");
        assert!(result.is_err(), "unknown intent must return error");
        match result.unwrap_err() {
            SynthesizeError::UnknownIntent(intent) => {
                assert_eq!(intent, "nonexistent:intent");
            }
            other => panic!("expected UnknownIntent, got {other:?}"),
        }
        let _ = std::fs::remove_file(&path);
    }
}
