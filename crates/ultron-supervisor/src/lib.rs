// Tasks 014/015 declare only `src/reaper.rs`, `src/oom.rs`, `src/heartbeat.rs` and their
// tests; none is reachable without these lines.
pub mod heartbeat;
pub mod oom;
pub mod policy;
pub mod reaper;
pub mod sandbox;
pub mod spawn;
pub mod subreaper;

pub use policy::{
    DagFailure, RestartPolicy, RestartSupervisor, SupervisorConfig, SupervisorError,
    WorkerDefinition,
};
pub use heartbeat::{
    HeartbeatConfig, HeartbeatMonitor, HeartbeatState, Termination, UNRESPONSIVE,
};
pub use oom::{OomError, OomGuard, OomVerdict, Rss};
pub use reaper::{ExitReason, Reaper, ReaperStats, WorkerEntry, WorkerRegistry};
pub use sandbox::{SandboxConfig, SandboxError, WorkerClass, WorkerRules};
pub use spawn::{SpawnError, WorkerHandle, WorkerSpec};
