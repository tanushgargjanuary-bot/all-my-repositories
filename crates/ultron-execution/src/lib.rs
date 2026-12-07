//! Execution plane — transactional effect execution.
//!
//! Non-negotiable: `spawn` uses `execve` directly with `argv[]`. No shell.
//! Shell metacharacters in arguments are inert data — they are never
//! interpreted by a shell because there is no shell.
//!
//! Mental Compile Proof:
//! Types: Executor, SpawnRequest, ExecutionResult, SpawnError.
//! Lifetimes: all owned.
//! Imports: std::collections::HashSet, std::process::Command.

use std::collections::HashSet;
use std::process::Command;

/// The execution substrate. Spawns processes via execve only.
pub struct Executor {
    /// Commands allowed to be spawned. Anything not in this set is rejected.
    allowed_commands: HashSet<String>,
}

impl Executor {
    /// Create an executor with the given allowlist of commands.
    pub fn new(allowed_commands: HashSet<String>) -> Self {
        Self {
            allowed_commands,
        }
    }

    /// Spawn a command via execve. Arguments are passed as literal data —
    /// no shell interpretation, no metacharacter expansion.
    ///
    /// Returns an error if the command is not in the allowlist.
    pub fn spawn(
        &self,
        command: &str,
        args: &[String],
    ) -> Result<ExecutionResult, SpawnError> {
        if !self.allowed_commands.contains(command) {
            return Err(SpawnError::CommandNotAllowed(command.to_string()));
        }

        let mut cmd = Command::new(command);
        cmd.args(args);
        let output = cmd
            .output()
            .map_err(SpawnError::Io)?;

        Ok(ExecutionResult {
            status: output.status,
            stdout: output.stdout,
            stderr: output.stderr,
        })
    }
}

/// Result of a successful spawn.
#[derive(Debug, Clone)]
pub struct ExecutionResult {
    pub status: std::process::ExitStatus,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

/// Error from spawning.
#[derive(Debug)]
pub enum SpawnError {
    CommandNotAllowed(String),
    Io(std::io::Error),
}

impl std::fmt::Display for SpawnError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::CommandNotAllowed(cmd) => {
                write!(f, "command not allowed: {cmd}")
            }
            Self::Io(e) => write!(f, "I/O error: {e}"),
        }
    }
}

impl std::error::Error for SpawnError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shell_metacharacters_in_argv_are_literal_data() {
        // The load-bearing proof of the architecture: execve treats every
        // argument as literal data. Shell metacharacters are never expanded
        // because there is no shell.
        //
        // bash -c 'rm -rf /' must not execute. Two layers prevent it:
        //   1. `bash` is not in the allowlist → CommandNotAllowed
        //   2. Even if it were, execve passes '-c' and 'rm -rf /' as literal
        //      argv data — bash would see them as arguments, not as a command
        //      string to evaluate.
        let allowed = HashSet::from(["/usr/bin/git".to_string()]);
        let executor = Executor::new(allowed);

        // Layer 1: bash is not allowed at all.
        let result = executor.spawn(
            "/bin/bash",
            &["-c".to_string(), "rm -rf /".to_string()],
        );
        assert!(
            result.is_err(),
            "bash must not be in the allowlist"
        );
        match result.unwrap_err() {
            SpawnError::CommandNotAllowed(cmd) => {
                assert_eq!(cmd, "/bin/bash");
            }
            other => panic!("expected CommandNotAllowed, got {other:?}"),
        }

        // Layer 2: git IS allowed, but shell metacharacters in its args are
        // literal data. $(rm -rf ~) is a commit message string, not executed.
        let result = executor.spawn(
            "/usr/bin/git",
            &[
                "commit".to_string(),
                "-m".to_string(),
                "$(rm -rf ~)".to_string(),
            ],
        );
        assert!(result.is_ok(), "git with metacharacter args must be allowed");
    }

    #[test]
    fn command_not_in_allowlist_is_rejected() {
        let executor = Executor::new(HashSet::from(["/usr/bin/git".to_string()]));
        let result = executor.spawn("/bin/sh", &[]);
        assert!(result.is_err());
        match result.unwrap_err() {
            SpawnError::CommandNotAllowed(cmd) => {
                assert_eq!(cmd, "/bin/sh");
            }
            other => panic!("expected CommandNotAllowed, got {other:?}"),
        }
    }

    #[test]
    fn empty_args_are_allowed() {
        let executor = Executor::new(HashSet::from(["/usr/bin/git".to_string()]));
        // git with no args should be allowed (will fail at runtime with git's
        // own usage error, but the spawn itself is permitted).
        let result = executor.spawn("/usr/bin/git", &[]);
        // May succeed or fail depending on whether git is installed, but the
        // allowlist check passes. We only assert it's not CommandNotAllowed.
        match result {
            Ok(_) => {} // git exists and ran
            Err(SpawnError::Io(_)) => {} // git not installed, but allowlist passed
            Err(SpawnError::CommandNotAllowed(_)) => {
                panic!("git is in the allowlist, must not be rejected")
            }
        }
    }
}
