use crate::sandbox::{self, SandboxConfig, SandboxError};
use crate::subreaper::{
    enable_child_subreaper, reap_adopted_children, register_child, unregister_child,
};
use prost::Message;
use std::collections::HashSet;
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{ExitStatus, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::process::{Child, Command};
use tokio::time::timeout;
use ultron_ipc::{FrameType, Ring};
use ultron_proto::ultron::v1::{WorkerControl, WorkerControlKind};

const RING_CAPACITY: u64 = 4096;
const DEFAULT_TERM_GRACE: Duration = Duration::from_millis(250);

#[derive(Debug)]
pub enum SpawnError {
    Io(io::Error),
    Ring(String),
    Sandbox(SandboxError),
    InvalidReady(String),
    ChildExited { pid: u32, status: ExitStatus },
    ReadyTimeout { pid: u32 },
    Stopped { pid: u32 },
    UnsuccessfulExit { pid: u32, status: ExitStatus },
}

impl std::fmt::Display for SpawnError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(error) => write!(formatter, "process handoff I/O error: {error}"),
            Self::Ring(error) => write!(formatter, "process handoff ring error: {error}"),
            Self::Sandbox(error) => write!(formatter, "{error}"),
            Self::InvalidReady(error) => write!(formatter, "invalid worker READY frame: {error}"),
            Self::ChildExited { pid, status } => {
                write!(formatter, "worker {pid} exited before READY: {status}")
            }
            Self::ReadyTimeout { pid } => {
                write!(
                    formatter,
                    "worker {pid} did not become ready before deadline"
                )
            }
            Self::Stopped { pid } => write!(formatter, "worker {pid} stopped before READY"),
            Self::UnsuccessfulExit { pid, status } => {
                write!(formatter, "worker {pid} exited unsuccessfully: {status}")
            }
        }
    }
}

impl std::error::Error for SpawnError {}

impl From<io::Error> for SpawnError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

impl From<SandboxError> for SpawnError {
    fn from(error: SandboxError) -> Self {
        Self::Sandbox(error)
    }
}

pub struct WorkerSpec {
    program: PathBuf,
    args: Vec<OsString>,
    environment: Vec<(OsString, OsString)>,
    ready_timeout: Duration,
    term_grace: Duration,
    ring_capacity: u64,
    sandbox: SandboxConfig,
}

impl WorkerSpec {
    pub fn new(program: impl AsRef<OsStr>) -> Self {
        Self {
            program: PathBuf::from(program.as_ref()),
            args: Vec::new(),
            environment: Vec::new(),
            ready_timeout: Duration::from_secs(30),
            term_grace: DEFAULT_TERM_GRACE,
            ring_capacity: RING_CAPACITY,
            sandbox: SandboxConfig::default(),
        }
    }

    pub fn arg(mut self, argument: impl Into<OsString>) -> Self {
        self.args.push(argument.into());
        self
    }

    pub fn env(mut self, key: impl Into<OsString>, value: impl Into<OsString>) -> Self {
        self.environment.push((key.into(), value.into()));
        self
    }

    pub fn ready_timeout(mut self, duration: Duration) -> Self {
        self.ready_timeout = duration;
        self
    }

    pub fn term_grace(mut self, duration: Duration) -> Self {
        self.term_grace = duration;
        self
    }

    pub fn ring_capacity(mut self, capacity: u64) -> Self {
        self.ring_capacity = capacity;
        self
    }

    pub fn sandbox(mut self, sandbox: SandboxConfig) -> Self {
        self.sandbox = sandbox;
        self
    }

    fn python_paths(&self) -> Vec<PathBuf> {
        self.environment
            .iter()
            .filter(|(key, _)| key == OsStr::new("PYTHONPATH"))
            .flat_map(|(_, value)| std::env::split_paths(value))
            .collect()
    }
}

struct RingDirectory {
    path: PathBuf,
}

impl RingDirectory {
    fn create() -> Result<Self, SpawnError> {
        static NEXT_ID: AtomicU64 = AtomicU64::new(0);
        let timestamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| io::Error::new(io::ErrorKind::Other, error))?
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "ultron-worker-{}-{timestamp}-{}",
            std::process::id(),
            NEXT_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)?;
        fs::create_dir(path.join("tmp"))?;
        Ok(Self { path })
    }

    fn down(&self) -> PathBuf {
        self.path.join("ring-down")
    }

    fn up(&self) -> PathBuf {
        self.path.join("ring-up")
    }

    fn temporary(&self) -> PathBuf {
        self.path.join("tmp")
    }
}

impl Drop for RingDirectory {
    fn drop(&mut self) {
        if let Err(error) = fs::remove_dir_all(&self.path) {
            if error.kind() != io::ErrorKind::NotFound {
                eprintln!(
                    "could not remove worker ring directory {}: {error}",
                    self.path.display()
                );
            }
        }
    }
}

pub struct WorkerHandle {
    child: Child,
    pid: u32,
    down: Ring,
    up: Ring,
    _directory: RingDirectory,
    term_grace: Duration,
}

impl WorkerHandle {
    pub async fn spawn(spec: WorkerSpec) -> Result<Self, SpawnError> {
        Self::spawn_with_probe(spec, sandbox::abi_version).await
    }

    pub(crate) async fn spawn_with_probe<F>(
        spec: WorkerSpec,
        abi_probe: F,
    ) -> Result<Self, SpawnError>
    where
        F: FnOnce() -> Result<u32, SandboxError>,
    {
        enable_child_subreaper()?;
        let abi = abi_probe()?;
        sandbox::validate_abi(spec.sandbox.class, abi)?;
        let directory = RingDirectory::create()?;
        let ruleset = sandbox::prepare_ruleset(
            &spec.sandbox,
            &directory.path,
            &directory.temporary(),
            &spec.program,
            &spec.python_paths(),
            abi,
        )?;
        let mut down = Ring::create(directory.down(), spec.ring_capacity)
            .map_err(|error| SpawnError::Ring(error.to_string()))?;
        let mut up = Ring::create(directory.up(), spec.ring_capacity)
            .map_err(|error| SpawnError::Ring(error.to_string()))?;
        let epoch = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| io::Error::new(io::ErrorKind::Other, error))?
            .as_nanos() as u64;
        down.set_epoch(epoch)?;
        up.set_epoch(epoch)?;
        down.fill_producer_pid();
        up.fill_consumer_pid();

        let mut command = Command::new(&spec.program);
        command
            .args(&spec.args)
            .env("ULTRON_RING_DOWN", directory.down())
            .env("ULTRON_RING_UP", directory.up())
            .env("ULTRON_RING_EPOCH", epoch.to_string())
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .kill_on_drop(true);
        for (key, value) in spec.environment {
            command.env(key, value);
        }
        command.env("TMPDIR", directory.temporary());
        sandbox::apply_before_exec(&mut command, ruleset);

        let child = command.spawn()?;
        let pid = child
            .id()
            .ok_or_else(|| io::Error::new(io::ErrorKind::Other, "spawned child has no pid"))?;
        register_child(pid)?;
        let mut worker = Self {
            child,
            pid,
            down,
            up,
            _directory: directory,
            term_grace: spec.term_grace,
        };
        worker.wait_ready(spec.ready_timeout).await?;
        Ok(worker)
    }

    pub fn pid(&self) -> u32 {
        self.pid
    }

    async fn wait_ready(&mut self, ready_timeout: Duration) -> Result<(), SpawnError> {
        let deadline = Instant::now() + ready_timeout;
        let excluded = HashSet::from([self.pid]);
        loop {
            if let Err(error) = reap_adopted_children(&excluded) {
                self.terminate_and_reap().await?;
                return Err(SpawnError::Io(error));
            }
            if process_is_stopped(self.pid)? {
                self.terminate_and_reap().await?;
                return Err(SpawnError::Stopped { pid: self.pid });
            }
            let frame = match self.up.try_pop() {
                Ok(frame) => frame,
                Err(error) => {
                    self.terminate_and_reap().await?;
                    return Err(SpawnError::Ring(error.to_string()));
                }
            };
            if let Some((frame_type, payload)) = frame {
                if frame_type != FrameType::Control {
                    self.terminate_and_reap().await?;
                    return Err(SpawnError::InvalidReady(format!(
                        "expected CONTROL, received {frame_type:?}"
                    )));
                }
                let control = match WorkerControl::decode(payload.as_slice()) {
                    Ok(control) => control,
                    Err(error) => {
                        self.terminate_and_reap().await?;
                        return Err(SpawnError::InvalidReady(error.to_string()));
                    }
                };
                if control.kind != WorkerControlKind::Ready as i32 || !control.ready {
                    self.terminate_and_reap().await?;
                    return Err(SpawnError::InvalidReady(
                        "CONTROL frame did not declare READY".into(),
                    ));
                }
                return Ok(());
            }

            if let Some(status) = self.child.try_wait()? {
                unregister_child(self.pid);
                return Err(SpawnError::ChildExited {
                    pid: self.pid,
                    status,
                });
            }
            if Instant::now() >= deadline {
                self.terminate_and_reap().await?;
                return Err(SpawnError::ReadyTimeout { pid: self.pid });
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }

    pub async fn shutdown(mut self) -> Result<ExitStatus, SpawnError> {
        self.down
            .try_push(FrameType::Shutdown, &[])
            .map_err(|error| SpawnError::Ring(error.to_string()))?;
        let status = match timeout(self.term_grace, self.child.wait()).await {
            Ok(result) => result?,
            Err(_) => self.terminate_and_reap().await?,
        };
        unregister_child(self.pid);
        if !status.success() {
            return Err(SpawnError::UnsuccessfulExit {
                pid: self.pid,
                status,
            });
        }
        Ok(status)
    }

    async fn terminate_and_reap(&mut self) -> Result<ExitStatus, SpawnError> {
        if let Some(status) = self.child.try_wait()? {
            unregister_child(self.pid);
            return Ok(status);
        }
        let result = unsafe {
            // Safety: Sends SIGTERM to the worker process identified by self.pid,
            // which was obtained from the spawned child's id(). ESRCH (process
            // already exited) is handled gracefully below.
            libc::kill(self.pid as libc::pid_t, libc::SIGTERM)
        };
        if result == -1 {
            let error = io::Error::last_os_error();
            if error.raw_os_error() != Some(libc::ESRCH) {
                return Err(SpawnError::Io(error));
            }
        }
        if let Ok(status) = timeout(self.term_grace, self.child.wait()).await {
            let status = status?;
            unregister_child(self.pid);
            return Ok(status);
        }
        self.child.start_kill()?;
        let status = self.child.wait().await?;
        unregister_child(self.pid);
        Ok(status)
    }
}

impl Drop for WorkerHandle {
    fn drop(&mut self) {
        unregister_child(self.pid);
    }
}

fn process_is_stopped(pid: u32) -> io::Result<bool> {
    let stat = match fs::read_to_string(Path::new("/proc").join(pid.to_string()).join("stat")) {
        Ok(stat) => stat,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(error),
    };
    let state = stat
        .rsplit_once(") ")
        .and_then(|(_, remainder)| remainder.chars().next())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "malformed /proc stat"))?;
    Ok(matches!(state, 'T' | 't'))
}
