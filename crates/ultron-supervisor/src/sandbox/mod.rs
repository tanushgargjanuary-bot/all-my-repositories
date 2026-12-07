mod landlock;

use std::io;
use std::path::{Path, PathBuf};

pub use landlock::abi_version;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkerClass {
    Voice,
    A11y,
    Cdp,
    Subos,
    Memory,
    Referee,
    Gamescope,
    Echo,
}

impl WorkerClass {
    fn network_ports(self) -> Vec<u16> {
        match self {
            Self::Voice => vec![11434],
            Self::Cdp => (9222..=9300).collect(),
            _ => Vec::new(),
        }
    }

    fn executable_names(self) -> &'static [&'static str] {
        match self {
            Self::Voice => &["python3", "piper", "whisper"],
            Self::A11y | Self::Memory => &["python3"],
            Self::Cdp => &["ultron-cdp"],
            Self::Subos => &["python3", "lldb-server"],
            Self::Referee => &["python3", "lake", "lean"],
            Self::Gamescope => &["gamescope"],
            Self::Echo => &[],
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkerRules {
    pub read_allowlist: Vec<PathBuf>,
    pub write_allowlist: Vec<PathBuf>,
    pub exec_allowlist: Vec<String>,
    pub network_ports: Vec<u16>,
    pub ptrace: bool,
    pub denied_paths: Vec<PathBuf>,
}

#[derive(Debug, Clone)]
pub struct SandboxConfig {
    pub class: WorkerClass,
    extra_read: Vec<PathBuf>,
    extra_write: Vec<PathBuf>,
}

impl SandboxConfig {
    pub fn new(class: WorkerClass) -> Self {
        Self {
            class,
            extra_read: Vec::new(),
            extra_write: Vec::new(),
        }
    }

    pub fn allow_read(mut self, path: impl Into<PathBuf>) -> Self {
        self.extra_read.push(path.into());
        self
    }

    pub fn allow_write(mut self, path: impl Into<PathBuf>) -> Self {
        self.extra_write.push(path.into());
        self
    }
}

impl Default for SandboxConfig {
    fn default() -> Self {
        Self::new(WorkerClass::Echo)
    }
}

#[derive(Debug)]
pub enum SandboxError {
    Io(io::Error),
    LandlockUnavailable(io::Error),
    LandlockTooOld { found: u32, required: u32 },
    Ruleset(String),
    InvalidPath(PathBuf),
    ExecutableNotAllowed(PathBuf),
}

impl std::fmt::Display for SandboxError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(error) => write!(formatter, "sandbox I/O error: {error}"),
            Self::LandlockUnavailable(error) => {
                write!(formatter, "Landlock is unavailable: {error}")
            }
            Self::LandlockTooOld { found, required } => {
                write!(
                    formatter,
                    "Landlock ABI {found} is below required ABI {required}"
                )
            }
            Self::Ruleset(error) => write!(formatter, "could not build Landlock ruleset: {error}"),
            Self::InvalidPath(path) => {
                write!(
                    formatter,
                    "sandbox allowlist path is not available: {}",
                    path.display()
                )
            }
            Self::ExecutableNotAllowed(path) => write!(
                formatter,
                "worker executable is not in its sandbox allowlist: {}",
                path.display()
            ),
        }
    }
}

impl std::error::Error for SandboxError {}

pub fn worker_rules(config: &SandboxConfig) -> WorkerRules {
    let mut read_allowlist = vec![PathBuf::from("/usr"), PathBuf::from("/lib")];
    let mut write_allowlist = Vec::new();
    let mut denied_paths = Vec::new();

    match config.class {
        WorkerClass::Voice => {
            read_allowlist.push(PathBuf::from("/dev/shm/ultron/models"));
        }
        WorkerClass::Subos => {
            read_allowlist.push(PathBuf::from("/proc"));
            denied_paths.push(PathBuf::from("/proc/*/environ"));
        }
        WorkerClass::Memory => {
            read_allowlist.push(PathBuf::from("/dev/shm/ultron/db"));
            write_allowlist.push(PathBuf::from("/dev/shm/ultron/db"));
            write_allowlist.push(PathBuf::from("/dev/shm/ultron/db-wal"));
        }
        WorkerClass::Referee => {
            read_allowlist.extend([
                PathBuf::from("/opt/lean"),
                PathBuf::from("/opt/cedar-spec"),
                PathBuf::from("/dev/shm/ultron/anchor"),
            ]);
            write_allowlist.push(PathBuf::from("/tmp/referee"));
        }
        WorkerClass::Gamescope => {
            read_allowlist.push(PathBuf::from("/opt/ultron/app"));
            write_allowlist.extend([
                PathBuf::from("/run/user/1000/gamescope"),
                PathBuf::from("/tmp"),
            ]);
        }
        WorkerClass::A11y | WorkerClass::Cdp | WorkerClass::Echo => {}
    }

    read_allowlist.extend(config.extra_read.iter().cloned());
    write_allowlist.extend(config.extra_write.iter().cloned());

    WorkerRules {
        read_allowlist,
        write_allowlist,
        exec_allowlist: config
            .class
            .executable_names()
            .iter()
            .map(|name| (*name).to_owned())
            .collect(),
        network_ports: config.class.network_ports(),
        ptrace: config.class == WorkerClass::Subos,
        denied_paths,
    }
}

pub(crate) fn validate_abi(class: WorkerClass, abi: u32) -> Result<(), SandboxError> {
    if abi == 0 {
        return Err(SandboxError::LandlockTooOld {
            found: abi,
            required: 1,
        });
    }
    if !class.network_ports().is_empty() && abi < 4 {
        return Err(SandboxError::LandlockTooOld {
            found: abi,
            required: 4,
        });
    }
    Ok(())
}

pub(crate) fn prepare_ruleset(
    config: &SandboxConfig,
    ring_dir: &Path,
    temporary_dir: &Path,
    program: &Path,
    python_paths: &[PathBuf],
    abi: u32,
) -> Result<std::os::fd::OwnedFd, SandboxError> {
    landlock::prepare_ruleset(config, ring_dir, temporary_dir, program, python_paths, abi)
}

pub(crate) fn apply_before_exec(
    command: &mut tokio::process::Command,
    ruleset: std::os::fd::OwnedFd,
) {
    landlock::apply_before_exec(command, ruleset);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn worker_allowlists_match_the_blueprint_table() {
        let voice = worker_rules(&SandboxConfig::new(WorkerClass::Voice));
        assert!(voice
            .read_allowlist
            .contains(&PathBuf::from("/dev/shm/ultron/models")));
        assert_eq!(voice.network_ports, [11434]);

        let a11y = worker_rules(&SandboxConfig::new(WorkerClass::A11y));
        assert_eq!(a11y.network_ports, []);

        let cdp = worker_rules(&SandboxConfig::new(WorkerClass::Cdp));
        assert_eq!(cdp.network_ports, (9222..=9300).collect::<Vec<_>>());

        let subos = worker_rules(&SandboxConfig::new(WorkerClass::Subos));
        assert!(subos.read_allowlist.contains(&PathBuf::from("/proc")));
        assert!(subos
            .denied_paths
            .contains(&PathBuf::from("/proc/*/environ")));
        assert!(subos.ptrace);

        let memory = worker_rules(&SandboxConfig::new(WorkerClass::Memory));
        assert!(memory
            .read_allowlist
            .contains(&PathBuf::from("/dev/shm/ultron/db")));
        assert!(memory
            .write_allowlist
            .contains(&PathBuf::from("/dev/shm/ultron/db-wal")));

        let referee = worker_rules(&SandboxConfig::new(WorkerClass::Referee));
        assert!(referee
            .read_allowlist
            .contains(&PathBuf::from("/opt/cedar-spec")));
        assert!(referee
            .write_allowlist
            .contains(&PathBuf::from("/tmp/referee")));

        let gamescope = worker_rules(&SandboxConfig::new(WorkerClass::Gamescope));
        assert!(gamescope
            .read_allowlist
            .contains(&PathBuf::from("/opt/ultron/app")));
        assert!(gamescope
            .write_allowlist
            .contains(&PathBuf::from("/run/user/1000/gamescope")));
    }

    #[test]
    fn networked_workers_fail_closed_below_abi_four() {
        assert!(matches!(
            validate_abi(WorkerClass::Voice, 3),
            Err(SandboxError::LandlockTooOld {
                found: 3,
                required: 4
            })
        ));
        assert!(validate_abi(WorkerClass::A11y, 3).is_ok());
    }
}
