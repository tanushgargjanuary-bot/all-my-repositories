use crate::spawn::{SpawnError, WorkerHandle, WorkerSpec};
use std::collections::VecDeque;
use std::io;
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::time::sleep;

const PROCESS_EXIT_POLL: Duration = Duration::from_millis(1);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RestartPolicy {
    OneForOne,
    RestForOne,
}

#[derive(Clone)]
pub struct WorkerDefinition {
    name: String,
    restart_policy: RestartPolicy,
    create_spec: Arc<dyn Fn() -> WorkerSpec + Send + Sync>,
}

impl WorkerDefinition {
    pub fn new(
        name: impl Into<String>,
        restart_policy: RestartPolicy,
        create_spec: impl Fn() -> WorkerSpec + Send + Sync + 'static,
    ) -> Self {
        Self {
            name: name.into(),
            restart_policy,
            create_spec: Arc::new(create_spec),
        }
    }

    fn spec(&self) -> WorkerSpec {
        (self.create_spec)()
    }
}

#[derive(Debug, Clone)]
pub struct SupervisorConfig {
    pub max_restarts: usize,
    pub window: Duration,
    pub kill_timeout: Duration,
}

impl Default for SupervisorConfig {
    fn default() -> Self {
        Self {
            max_restarts: 5,
            window: Duration::from_secs(60),
            kill_timeout: Duration::from_millis(200),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DagFailure {
    pub dag_node_id: String,
    pub state: &'static str,
    pub reason: &'static str,
    pub restart_order: Vec<String>,
    pub stopped_workers: Vec<String>,
}

#[derive(Debug)]
pub enum SupervisorError {
    UnknownWorker(String),
    WorkerStopped(String),
    Signal(io::Error),
    ProcessExitTimeout { pid: u32 },
    Restart(SpawnError),
    Stop(SpawnError),
}

impl std::fmt::Display for SupervisorError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::UnknownWorker(name) => write!(formatter, "unknown worker {name}"),
            Self::WorkerStopped(name) => write!(formatter, "worker {name} is already stopped"),
            Self::Signal(error) => write!(formatter, "could not signal worker: {error}"),
            Self::ProcessExitTimeout { pid } => {
                write!(
                    formatter,
                    "worker process {pid} did not exit before deadline"
                )
            }
            Self::Restart(error) => write!(formatter, "could not restart worker: {error}"),
            Self::Stop(error) => write!(formatter, "could not stop worker: {error}"),
        }
    }
}

impl std::error::Error for SupervisorError {}

struct RuntimeWorker {
    definition: WorkerDefinition,
    handle: Option<WorkerHandle>,
    restart_times: VecDeque<Instant>,
}

pub struct RestartSupervisor {
    workers: Vec<RuntimeWorker>,
    config: SupervisorConfig,
    failures: Vec<DagFailure>,
}

impl RestartSupervisor {
    pub async fn start(
        definitions: Vec<WorkerDefinition>,
        config: SupervisorConfig,
    ) -> Result<Self, SupervisorError> {
        let mut workers = Vec::with_capacity(definitions.len());
        for definition in definitions {
            let handle = WorkerHandle::spawn(definition.spec())
                .await
                .map_err(SupervisorError::Restart)?;
            workers.push(RuntimeWorker {
                definition,
                handle: Some(handle),
                restart_times: VecDeque::new(),
            });
        }
        Ok(Self {
            workers,
            config,
            failures: Vec::new(),
        })
    }

    pub fn worker_pid(&self, name: &str) -> Option<u32> {
        self.worker(name)
            .and_then(|worker| worker.handle.as_ref())
            .map(WorkerHandle::pid)
    }

    pub fn failures(&self) -> &[DagFailure] {
        &self.failures
    }

    pub async fn handle_failure(
        &mut self,
        name: &str,
        dag_node_id: impl Into<String>,
    ) -> Result<DagFailure, SupervisorError> {
        let failed_index = self
            .workers
            .iter()
            .position(|worker| worker.definition.name == name)
            .ok_or_else(|| SupervisorError::UnknownWorker(name.to_owned()))?;
        let failed_worker = &self.workers[failed_index];
        let failed_pid = failed_worker
            .handle
            .as_ref()
            .map(WorkerHandle::pid)
            .ok_or_else(|| SupervisorError::WorkerStopped(name.to_owned()))?;
        self.wait_for_exit(failed_pid).await?;

        let restart_policy = self.workers[failed_index].definition.restart_policy;
        let targets = match restart_policy {
            RestartPolicy::OneForOne => vec![failed_index],
            RestartPolicy::RestForOne => (failed_index..self.workers.len()).collect(),
        };
        let now = Instant::now();
        let blocked = targets.iter().find_map(|index| {
            let worker = &mut self.workers[*index];
            while worker
                .restart_times
                .front()
                .is_some_and(|restart| now.duration_since(*restart) >= self.config.window)
            {
                worker.restart_times.pop_front();
            }
            (worker.restart_times.len() >= self.config.max_restarts)
                .then(|| worker.definition.name.clone())
        });

        let mut failure = DagFailure {
            dag_node_id: dag_node_id.into(),
            state: "FAILED",
            reason: "FAILED_WORKER_CRASH",
            restart_order: Vec::new(),
            stopped_workers: Vec::new(),
        };

        if blocked.is_some() {
            for index in &targets {
                let worker = &mut self.workers[*index];
                if let Some(handle) = worker.handle.take() {
                    if *index == failed_index {
                        match handle.shutdown().await {
                            Ok(_) | Err(SpawnError::UnsuccessfulExit { .. }) => {}
                            Err(error) => return Err(SupervisorError::Stop(error)),
                        }
                    } else {
                        handle.shutdown().await.map_err(SupervisorError::Stop)?;
                    }
                }
                failure.stopped_workers.push(worker.definition.name.clone());
            }
            let failure = self.record(failure);
            return Ok(failure);
        }

        for index in targets {
            let worker = &mut self.workers[index];
            if let Some(handle) = worker.handle.take() {
                if index == failed_index {
                    match handle.shutdown().await {
                        Ok(_) | Err(SpawnError::UnsuccessfulExit { .. }) => {}
                        Err(error) => return Err(SupervisorError::Stop(error)),
                    }
                } else {
                    handle.shutdown().await.map_err(SupervisorError::Stop)?;
                }
            }
            let handle = WorkerHandle::spawn(worker.definition.spec())
                .await
                .map_err(SupervisorError::Restart)?;
            worker.restart_times.push_back(Instant::now());
            worker.handle = Some(handle);
            failure.restart_order.push(worker.definition.name.clone());
        }

        Ok(self.record(failure))
    }

    async fn wait_for_exit(&self, pid: u32) -> Result<(), SupervisorError> {
        let deadline = Instant::now() + self.config.kill_timeout;
        loop {
            if process_has_exited(pid).map_err(SupervisorError::Signal)? {
                return Ok(());
            }
            if Instant::now() >= deadline {
                return Err(SupervisorError::ProcessExitTimeout { pid });
            }
            sleep(PROCESS_EXIT_POLL).await;
        }
    }

    fn record(&mut self, failure: DagFailure) -> DagFailure {
        self.failures.push(failure.clone());
        failure
    }

    fn worker(&self, name: &str) -> Option<&RuntimeWorker> {
        self.workers
            .iter()
            .find(|worker| worker.definition.name == name)
    }
}

fn process_has_exited(pid: u32) -> io::Result<bool> {
    let path = format!("/proc/{pid}/stat");
    let stat = match std::fs::read_to_string(path) {
        Ok(stat) => stat,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(true),
        Err(error) => return Err(error),
    };
    let state = stat
        .rsplit_once(") ")
        .and_then(|(_, remainder)| remainder.chars().next())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "malformed /proc stat"))?;
    Ok(state == 'Z')
}
