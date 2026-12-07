//! Configuration loading for the authority plane.
//!
//! Loads synthesize.toml and the op registry config. Validated at startup.
//!
//! Mental Compile Proof:
//! Types: AuthorityConfig, ConfigError.
//! Lifetimes: all owned.
//! Imports: std::path::Path, crate::synthesize::{SchemaStore, SynthesizeTable},
//! crate::reference::OpRegistry.

use crate::reference::OpRegistry;
use crate::synthesize::{SchemaStore, SynthesizeTable};
use std::path::Path;

/// Complete authority plane configuration.
#[derive(Debug, Clone)]
pub struct AuthorityConfig {
    pub synthesize: SynthesizeTable,
    pub ops: OpRegistry,
    pub schema_store: SchemaStore,
}

/// Error loading authority configuration.
#[derive(Debug)]
pub enum ConfigError {
    Io(std::io::Error),
    Synthesize(crate::synthesize::SynthesizeError),
    Toml(toml::de::Error),
}

impl std::fmt::Display for ConfigError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(e) => write!(f, "I/O error: {e}"),
            Self::Synthesize(e) => write!(f, "synthesize error: {e}"),
            Self::Toml(e) => write!(f, "TOML parse error: {e}"),
        }
    }
}

impl std::error::Error for ConfigError {}

impl AuthorityConfig {
    /// Load the authority plane configuration from a directory containing
    /// `synthesize.toml` and optionally `ops.toml`.
    ///
    /// Phase 0: `schema_store` starts empty (deferred from Phase 0 — full
    /// schema compilation lives here eventually). synthesize.toml entries
    /// referencing schemas not in the store are rejected at startup.
    pub fn load(dir: &Path) -> Result<Self, ConfigError> {
        let schema_store = SchemaStore::default();
        let synth_path = dir.join("synthesize.toml");
        let synthesize =
            SynthesizeTable::load(&synth_path, &schema_store)
                .map_err(ConfigError::Synthesize)?;

        let ops_path = dir.join("ops.toml");
        let ops = if ops_path.exists() {
            let contents = std::fs::read_to_string(&ops_path).map_err(ConfigError::Io)?;
            toml::from_str::<OpRegistryConfig>(&contents)
                .map_err(ConfigError::Toml)?
                .into_registry()
        } else {
            OpRegistry::default()
        };

        Ok(Self { synthesize, ops, schema_store })
    }
}

/// Intermediate struct for parsing ops.toml.
#[derive(Debug, Clone, Deserialize)]
struct OpRegistryConfig {
    pub ops: Vec<OpConfigEntry>,
}

#[derive(Debug, Clone, Deserialize)]
struct OpConfigEntry {
    pub name: String,
    pub arg_count: usize,
    pub arg_types: Vec<String>,
}

impl OpRegistryConfig {
    fn into_registry(self) -> OpRegistry {
        let mut ops = HashMap::new();
        for entry in self.ops {
            ops.insert(
                entry.name.clone(),
                crate::reference::OpConfig {
                    name: entry.name,
                    arg_count: entry.arg_count,
                    arg_types: entry.arg_types,
                },
            );
        }
        OpRegistry { ops }
    }
}

use std::collections::HashMap;
use serde::Deserialize;
