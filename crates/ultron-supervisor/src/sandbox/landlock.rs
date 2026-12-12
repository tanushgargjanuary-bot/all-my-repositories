use super::{worker_rules, SandboxConfig, SandboxError};
use landlock::{
    Access, AccessFs, AccessNet, CompatLevel, Compatible, NetPort, PathBeneath, PathFd, Ruleset,
    RulesetAttr, RulesetCreatedAttr, ABI,
};
use std::ffi::OsStr;
use std::io;
use std::os::fd::{AsRawFd, OwnedFd};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use tokio::process::Command;

const LANDLOCK_CREATE_RULESET_VERSION: libc::c_long = 1;
const LANDLOCK_CREATE_RULESET_SYSCALL: libc::c_long = 444;
const LANDLOCK_RESTRICT_SELF_SYSCALL: libc::c_long = 446;
const PR_SET_NO_NEW_PRIVS: libc::c_int = 38;

pub fn abi_version() -> Result<u32, SandboxError> {
    let result = unsafe {
        // Safety: Invokes the landlock_create_ruleset(2) syscall with a null
        // ruleset attr pointer and zero size to query the supported Landlock ABI
        // version. This is the documented kernel interface for ABI discovery;
        // passing null with size 0 does not create a ruleset, it only returns
        // the version number.
        libc::syscall(
            LANDLOCK_CREATE_RULESET_SYSCALL,
            std::ptr::null::<libc::c_void>(),
            0usize,
            LANDLOCK_CREATE_RULESET_VERSION,
        )
    };
    if result < 0 {
        let error = io::Error::last_os_error();
        return Err(SandboxError::LandlockUnavailable(error));
    }
    Ok(result as u32)
}

pub(super) fn prepare_ruleset(
    config: &SandboxConfig,
    ring_dir: &Path,
    temporary_dir: &Path,
    program: &Path,
    python_paths: &[PathBuf],
    abi_version: u32,
) -> Result<OwnedFd, SandboxError> {
    let mut rules = worker_rules(config);
    rules.read_allowlist.extend(python_paths.iter().cloned());
    rules.read_allowlist.push(ring_dir.to_path_buf());
    rules.write_allowlist.push(ring_dir.to_path_buf());
    rules.write_allowlist.push(temporary_dir.to_path_buf());

    let executable = resolve_executable(program)?;
    let mut allowed_exec_paths = Vec::new();
    for name in &rules.exec_allowlist {
        if let Some(path) = resolve_executable_name(name) {
            allowed_exec_paths.push(path);
        }
    }
    allowed_exec_paths.sort();
    allowed_exec_paths.dedup();
    if !rules.exec_allowlist.is_empty() && !allowed_exec_paths.contains(&executable) {
        return Err(SandboxError::ExecutableNotAllowed(program.to_path_buf()));
    }

    let mut exec_paths = vec![executable];
    exec_paths.extend(allowed_exec_paths);
    exec_paths.sort();
    exec_paths.dedup();

    let abi = match abi_version.min(4) {
        1 => ABI::V1,
        2 => ABI::V2,
        3 => ABI::V3,
        4 => ABI::V4,
        _ => {
            return Err(SandboxError::LandlockTooOld {
                found: abi_version,
                required: 1,
            })
        }
    };
    let mut ruleset = Ruleset::default()
        .set_compatibility(CompatLevel::HardRequirement)
        .handle_access(AccessFs::from_all(abi))
        .map_err(|error| SandboxError::Ruleset(error.to_string()))?;
    let network_access = AccessNet::from_all(abi);
    if !network_access.is_empty() {
        ruleset = ruleset
            .handle_access(network_access)
            .map_err(|error| SandboxError::Ruleset(error.to_string()))?;
    }
    let mut handled = ruleset
        .create()
        .map_err(|error| SandboxError::Ruleset(error.to_string()))?;

    let mut path_rules = Vec::new();
    merge_rule(
        &mut path_rules,
        PathBuf::from("/tmp"),
        AccessFs::ReadDir.into(),
    );
    for path in &rules.read_allowlist {
        merge_rule(&mut path_rules, path.clone(), AccessFs::from_read(abi));
    }
    for path in &rules.write_allowlist {
        let write_access = if path.is_dir() {
            AccessFs::from_write(abi)
        } else {
            AccessFs::from_write(abi) & AccessFs::from_file(abi)
        };
        merge_rule(&mut path_rules, path.clone(), write_access);
    }
    for path in exec_paths {
        merge_rule(&mut path_rules, path, AccessFs::Execute.into());
    }

    for (path, access) in path_rules {
        add_path_rule(&mut handled, &path, access)?;
    }
    if !rules.network_ports.is_empty() {
        (&mut handled)
            .add_rule(NetPort::new(0, AccessNet::BindTcp))
            .map_err(|error| SandboxError::Ruleset(error.to_string()))?;
        for port in rules.network_ports {
            (&mut handled)
                .add_rule(NetPort::new(port, AccessNet::ConnectTcp))
                .map_err(|error| SandboxError::Ruleset(error.to_string()))?;
        }
    }

    Option::<OwnedFd>::from(handled).ok_or_else(|| {
        SandboxError::Ruleset("Landlock ruleset did not provide an enforceable descriptor".into())
    })
}

fn merge_rule(
    rules: &mut Vec<(PathBuf, landlock::BitFlags<AccessFs>)>,
    path: PathBuf,
    access: landlock::BitFlags<AccessFs>,
) {
    if let Some((_, existing)) = rules.iter_mut().find(|(existing, _)| *existing == path) {
        *existing |= access;
    } else {
        rules.push((path, access));
    }
}

fn add_path_rule(
    ruleset: &mut landlock::RulesetCreated,
    path: &Path,
    access: landlock::BitFlags<AccessFs>,
) -> Result<(), SandboxError> {
    if access.is_empty() {
        return Ok(());
    }
    let path_fd = PathFd::new(path).map_err(|_| SandboxError::InvalidPath(path.to_path_buf()))?;
    ruleset
        .add_rule(PathBeneath::new(path_fd, access))
        .map_err(|error| SandboxError::Ruleset(error.to_string()))?;
    Ok(())
}

fn resolve_executable(program: &Path) -> Result<PathBuf, SandboxError> {
    if program.components().count() > 1 {
        return program
            .canonicalize()
            .map_err(|_| SandboxError::InvalidPath(program.to_path_buf()));
    }
    resolve_executable_name(program.to_string_lossy().as_ref())
        .ok_or_else(|| SandboxError::InvalidPath(program.to_path_buf()))
}

fn resolve_executable_name(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path)
        .map(|directory| directory.join(OsStr::new(name)))
        .find_map(|candidate| {
            candidate
                .is_file()
                .then(|| candidate.canonicalize().ok())
                .flatten()
        })
}

pub(super) fn apply_before_exec(command: &mut Command, ruleset: OwnedFd) {
    unsafe {
        // Safety: Sets up a pre_exec hook that runs in the child between fork
        // and execve. Inside the hook:
        //   1. prctl(PR_SET_NO_NEW_PRIVS) prevents privilege escalation via
        //      setuid binaries, required by the kernel before Landlock.
        //   2. landlock_restrict_self(2) attaches the Landlock ruleset to the
        //      calling thread. `ruleset.as_raw_fd()` is a valid fd owned by the
        //      caller, and it remains valid because the OwnedFd is moved into
        //      the closure (not shown here; see spawn.rs which transfers it).
        command.as_std_mut().pre_exec(move || {
            if libc::prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == -1 {
                return Err(io::Error::last_os_error());
            }
            let result = libc::syscall(LANDLOCK_RESTRICT_SELF_SYSCALL, ruleset.as_raw_fd(), 0u32);
            if result == -1 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        });
    }
}

#[cfg(test)]
mod tests {
    use super::super::WorkerClass;
    use super::*;
    use crate::spawn::{SpawnError, WorkerSpec};
    use std::fs;
    use std::time::Duration;

    #[tokio::test]
    async fn landlock_abi_3_rejects_network_worker_before_spawn() {
        let marker =
            std::env::temp_dir().join(format!("ultron-landlock-marker-{}", std::process::id()));
        let _ = fs::remove_file(&marker);
        let spec = WorkerSpec::new("python3")
            .arg("-c")
            .arg(format!(
                "open({:?}, 'w').write('spawned')",
                marker.to_string_lossy()
            ))
            .ready_timeout(Duration::from_millis(100))
            .sandbox(SandboxConfig::new(WorkerClass::Voice));
        let result = crate::spawn::WorkerHandle::spawn_with_probe(spec, || Ok(3)).await;

        assert!(matches!(
            result,
            Err(SpawnError::Sandbox(SandboxError::LandlockTooOld {
                found: 3,
                required: 4
            }))
        ));
        assert!(!marker.exists());
    }
}
