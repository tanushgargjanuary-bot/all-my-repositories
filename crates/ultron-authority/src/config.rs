//! Configuration loading for the authority plane.
//!
//! Loads synthesize.toml and the op registry config. Validated at startup.
//!
//! Mental Compile Proof:
//! Types: AuthorityConfig, ConfigError.
//! Lifetimes: all owned.
//! Imports: std::path::Path, crate::synthesize::SynthesizeTable,
//! crate::reference::OpRegistry.

use crate::reference::OpRegistry;
use crate::synthesize::SynthesizeTable;
use std::path::Path;

/// Complete authority plane configuration.
#[derive(Debug, Clone)]
pub struct AuthorityConfig {
    pub synthesize: SynthesizeTable,
    pub ops: OpRegistry,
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
    pub fn load(dir: &Path) -> Result<Self, ConfigError> {
        let synth_path = dir.join("synthesize.toml");
        let synthesize = SynthesizeTable::load(&synth_path).map_err(ConfigError::Synthesize)?;

        let ops_path = dir.join("ops.toml");
        let ops = if ops_path.exists() {
            let contents = std::fs::read_to_string(&ops_path).map_err(ConfigError::Io)?;
            toml::from_str::<OpRegistryConfig>(&contents)
                .map_err(ConfigError::Toml)?
                .into_registry()
        } else {
            OpRegistry::default()
        };

        Ok(Self { synthesize, ops })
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
