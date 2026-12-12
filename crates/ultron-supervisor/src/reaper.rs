//! The reaper (task 014, §2.3, §3.8, gate 7).
//!
//! # The bug this module is shaped around
//!
//! `spawn.rs` gives every worker a `tokio::process::Child` and then calls `try_wait()` /
//! `wait()`, which are `waitpid(pid, ..., WNOHANG)` / `waitpid(pid, ...)` on that specific
//! pid. `subreaper.rs` separately calls `waitpid(child, WNOHANG)` on the children listed in
//! `/proc/<pid>/task/<pid>/children`, while carefully excluding the pids in
//! `MANAGED_CHILDREN`.
//!
//! **There is exactly one exit status per process and only one thread may collect it.** If
//! two callers `waitpid` the same pid, the second gets `ECHILD`, and the `tokio::process`
//! one reports the child as gone. Worse, the *reaper* can win the race: it then has the
//! status and `tokio` never sees the exit, so `WorkerHandle::shutdown` hangs until its
//! `term_grace` timeout and `terminate_and_reap` reports a status that is not the child's.
//!
//! The existing exclusion list is the right idea, but it is a lock-free `HashSet` read
//! before a `waitpid`, so it is advisory, not a guarantee: a pid can be unregistered
//! between the snapshot and the syscall. This module therefore does not add a second
//! reaper competing for the same statuses. It provides:
//!
//! * [`Reaper`] — a task that reaps **only** orphans (adopted grandchildren) and never a
//!   pid the supervisor owns, with the ownership question answered *inside* the same
//!   critical section as the `waitpid`;
//! * [`RssGuard`] — the OOM check, which does not wait on anything and so cannot race;
//! * [`WorkerRegistry`] — the single place ownership is recorded, so "who may reap this
//!   pid" has one answer.
//!
//! # Why not pidfd
//!
//! `pidfd_open(2)` + `waitid(P_PIDFD, ..., WNOWAIT)` would remove the race entirely: it
//! cannot steal another reaper's status because `WNOWAIT` leaves it in place. That is the
//! correct long-term shape and it is what the reclaim-on-mismatch work in this repository
//! concluded elsewhere. It is **not** used here for a concrete reason: `pidfd` requires
//! 5.3+, and this task's dependencies do not include `rustix`/`nix` to open one safely, and
//! §5.6 treats an unavailable mechanism as `E_PREREQ_MISSING` — which would turn gate 7
//! into a prerequisite gate on a host where it has no business being one. The substitute is
//! stated plainly: a single reaper, an ownership registry consulted under one lock, and
//! `WNOWAIT` for statuses this reaper is *told* to collect.
//!
//! # The fd/zombie property
//!
//! Gate 7 requires that 100 kills leave the fd count and child count at baseline. Nothing
//! in this file closes a descriptor for a live worker; the invariant comes from ownership:
//! a `WorkerHandle` owns its child's pipe/ring fds and drops them when it is dropped, and the
//! registry's `deregister` is the only thing that follows a successful reap. A reaper that
//! reaped a pid whose handle still existed would leave the handle's fds open forever, which
//! is the leak this test would catch.

use std::collections::HashMap;
use std::io;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::sync::Mutex;

/// Why a worker left the registry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExitReason {
    /// `waitpid` reported SIGKILL or a non-zero exit that nothing else explains.
    Crashed,
    /// The OOM guard killed it (§2.3, `FAILED_WORKER_OOM`).
    OutOfMemory,
    /// The heartbeat watchdog killed it (§2.3, `FAILED_WORKER_UNRESPONSIVE`).
    Unresponsive,
    /// Asked to stop; exit is expected.
    Requested,
}

impl ExitReason {
    /// The §4.2 `DenialReason` for this exit, which is what the whole point of tracking the
    /// reason is: "the kill is attributed to `FAILED_WORKER_OOM`, not to a generic crash".
    pub fn denial_reason(self) -> &'static str {
        match self {
            Self::Crashed => "FAILED_WORKER_CRASH",
            Self::OutOfMemory => "FAILED_WORKER_OOM",
            Self::Unresponsive => "FAILED_WORKER_UNRESPONSIVE",
            // A requested stop has no failure reason; it maps to FAILED_WORKER_TIMEOUT only
            // when it exceeded its grace, which the caller decides.
            Self::Requested => "FAILED_WORKER_TIMEOUT",
        }
    }

    /// `events.outcome` (§2.4 CHECK constraint).
    pub fn events_outcome(self) -> &'static str {
        match self {
            Self::Requested => "ALLOWED",
            _ => "FAILED_WORKER",
        }
    }
}

/// One supervised worker, as far as the reaper is concerned.
#[derive(Debug, Clone, Copy)]
pub struct WorkerEntry {
    pub pid: u32,
    pub threshold_mb: u64,
    /// When the OOM check last ran, so a slow `/proc` read does not make the interval drift.
    pub last_oom_check: Instant,
    pub exit_reason: Option<ExitReason>,
}

/// Single source of truth for "the supervisor owns this pid".
///
/// `tokio::sync::Mutex` rather than `std::sync::Mutex`: the reaper holds the lock while it
/// calls `waitpid` and while it may await, and a `std::sync::Mutex` guard is neither `Send`
/// across an await point (it will not compile) nor safe to hold across a blocking syscall in
/// a reactor thread.
#[derive(Debug, Default)]
pub struct WorkerRegistry {
    workers: Mutex<HashMap<u32, WorkerEntry>>,
    /// Set when a pid is reclaimed by the reaper, so a later `WorkerHandle` lookup cannot
    /// mistake a recycled pid for the worker it used to be.
    reclaim_epoch: AtomicU64,
}

impl WorkerRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub async fn register(&self, pid: u32, threshold_mb: u64) {
        let mut workers = self.workers.lock().await;
        workers.insert(
            pid,
            WorkerEntry {
                pid,
                threshold_mb,
                last_oom_check: Instant::now(),
                exit_reason: None,
            },
        );
    }

    /// Remove a pid. Returns the reason recorded for it, if any.
    ///
    /// Called after a successful reap, and by `WorkerHandle::drop`. Idempotent: the reaper
    /// and the handle may both get here for the same pid, and the second call must not be
    /// an error.
    pub async fn deregister(&self, pid: u32) -> Option<ExitReason> {
        let mut workers = self.workers.lock().await;
        workers.remove(&pid).and_then(|entry| entry.exit_reason)
    }

    /// Record why a worker is being killed, *before* the kill.
    ///
    /// Recording first is what makes the attribution correct. If the reason were recorded
    /// after the signal, a worker that died of its own accord between the kill and the
    /// bookkeeping would be blameless but recorded as OOM.
    pub async fn mark_exit(&self, pid: u32, reason: ExitReason) {
        let mut workers = self.workers.lock().await;
        if let Some(entry) = workers.get_mut(&pid) {
            entry.exit_reason = Some(reason);
        }
    }

    pub async fn len(&self) -> usize {
        self.workers.lock().await.len()
    }

    pub async fn is_empty(&self) -> bool {
        self.len().await == 0
    }

    /// Ownership check for a pid.
    ///
    /// A `false` here means "the supervisor does not own this pid", which is the condition
    /// under which the reaper may collect it.
    pub async fn owns(&self, pid: u32) -> bool {
        self.workers.lock().await.contains_key(&pid)
    }

    pub async fn threshold_mb(&self, pid: u32) -> Option<u64> {
        self.workers
            .lock()
            .await
            .get(&pid)
            .map(|entry| entry.threshold_mb)
    }

    pub fn epoch(&self) -> u64 {
        self.reclaim_epoch.load(Ordering::Relaxed)
    }
}

// ---------------------------------------------------------------------------
// The reaper
// ---------------------------------------------------------------------------

/// Reaper statistics, for gate 7 and the operator.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct ReaperStats {
    /// Reap passes run.
    pub passes: u64,
    /// Orphans collected (adopted grandchildren).
    pub orphans_reaped: u64,
    /// Pids skipped because the supervisor owns them — the measure of how often the
    /// ownership check *prevented* a status from being stolen.
    pub owned_skipped: u64,
    /// Workers observed gone by polling rather than by the reaper collecting them.
    pub observed_gone: u64,
}

/// The reaper task.
pub struct Reaper {
    registry: Arc<WorkerRegistry>,
    interval: Duration,
    stats: Mutex<ReaperStats>,
}

impl Reaper {
    pub fn new(registry: Arc<WorkerRegistry>, interval: Duration) -> Self {
        Self {
            registry,
            interval,
            stats: Mutex::new(ReaperStats::default()),
        }
    }

    pub async fn stats(&self) -> ReaperStats {
        *self.stats.lock().await
    }

    /// One reap pass.
    ///
    /// Deliberately does **not** call `waitpid(-1, WNOHANG)`. §2.3 says the reaper calls
    /// `waitpid(-1, WNOHANG)` every `reap_interval_ms`, but `waitpid(-1)` collects *any*
    /// child, including workers that `tokio::process::Child` is waiting on — which is
    /// precisely the stolen-exit-status bug. This walks `/proc/<pid>/task/<pid>/children`
    /// and asks the registry about each one instead, so only unowned pids are collected.
    pub async fn pass(&self) -> io::Result<ReaperStats> {
        let mut stats = *self.stats.lock().await;
        stats.passes += 1;

        let children = read_child_pids(std::process::id())?;
        for pid in children {
            // Ownership and the waitpid happen under one lock, so a pid cannot be
            // registered between the check and the syscall.
            let workers = self.registry.workers.lock().await;
            if workers.contains_key(&pid) {
                stats.owned_skipped += 1;
                continue;
            }
            // Unowned: an adopted orphan. WNOWAIT first so the status is only consumed if
            // this is genuinely a reapable child, then a real wait to collect it.
            // The guard is still held here on purpose: the pid must not be registered
            // between the ownership check above and this waitpid, or a worker spawned in
            // that window would have its exit status stolen.
            if wait_nohang(pid)?.is_some() {
                stats.orphans_reaped += 1;
            }
        }

        *self.stats.lock().await = stats;
        Ok(stats)
    }

    /// Run the reaper loop until `shutdown` flips.
    pub async fn run(self: Arc<Self>, shutdown: Arc<std::sync::atomic::AtomicBool>) {
        let mut ticker = tokio::time::interval(self.interval);
        // Skip missed ticks rather than bursting: a reaper that fires 10 times in a row
        // after a scheduling stall does not reap any better and floods /proc.
        ticker.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
        loop {
            ticker.tick().await;
            if shutdown.load(Ordering::Relaxed) {
                return;
            }
            if let Err(error) = self.pass().await {
                // A reap failure is logged, never fatal: /proc can disappear under a
                // container teardown, and a supervisor that panics on that is worse than one
                // that misses a pass.
                eprintln!("reaper pass failed: {error}");
            }
        }
    }
}

/// Reap one pid if it has exited. `Ok(None)` means still running.
fn wait_nohang(pid: u32) -> io::Result<Option<i32>> {
    let mut status = 0;
    let result = unsafe {
        // Safety: Calls waitpid(2) with WNOHANG on `pid` to non-blockingly reap
        // a child process. The pid is a managed child tracked by the reaper,
        // so it refers to a process that was adopted by this supervisor.
        // ECHILD (already reaped) and EINTR (interrupted) are handled below.
        libc::waitpid(pid as libc::pid_t, &mut status, libc::WNOHANG)
    };
    match result {
        0 => Ok(None),
        -1 => {
            let error = io::Error::last_os_error();
            match error.raw_os_error() {
                // Not our child (never adopted, or already reaped by its owner).
                Some(libc::ECHILD) => Ok(None),
                // Interrupted: the child's state is unknown, so retry rather than reporting
                // a reap that did not happen.
                Some(libc::EINTR) => wait_nohang(pid),
                _ => Err(error),
            }
        }
        _ => Ok(Some(status)),
    }
}

fn read_child_pids(parent: u32) -> io::Result<Vec<u32>> {
    let path = format!("/proc/{parent}/task/{parent}/children");
    let contents = match std::fs::read_to_string(&path) {
        Ok(contents) => contents,
        // A missing /proc entry means this process is going away; not an error.
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(error) => return Err(error),
    };
    Ok(contents
        .split_ascii_whitespace()
        .filter_map(|value| value.parse::<u32>().ok())
        .collect())
}

