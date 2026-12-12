//! Heartbeat timeout: declare a worker dead, then *prove* it was reaped (task 015, §2.3,
//! gate 9).
//!
//! # Why a heartbeat exists when `SIGKILL` already kills
//!
//! A worker that crashes is easy: `waitpid` returns and the supervisor restarts it. The case
//! this module exists for is a worker that is *blocked* — in a syscall, on a lock, in an
//! uninterruptible read — and therefore never exits on its own. Nothing reports it. Without a
//! timeout, the orchestrator waits forever and the DAG node hangs. §2.3: "A worker that is
//! blocked on a syscall without a heartbeat for 6 s is dead."
//!
//! # The part that is easy to get wrong, measured rather than assumed
//!
//! A `SIGSTOP`'d worker that is sent `SIGKILL` **does die** — but it becomes a **zombie**
//! and stays in `/proc` until somebody `waitpid`s it. Measured on this host:
//!
//! ```text
//! SIGSTOP               -> state T
//! SIGKILL (no wait)     -> state Z, /proc entry still present, for as long as you look
//! waitpid(pid)          -> /proc entry gone
//! ```
//!
//! So "killed" is not the property to assert. Gate 9 asserts `ps -o stat= -p <pid>` is
//! **empty** within 1 s, and a `Z` line is a failure — which distinguishes reaped from
//! merely signalled. A supervisor that kills and forgets passes a naive exit-status check and
//! fails this one, and the bug it represents is real: zombies accumulate until the pid table
//! or the child limit is exhausted and the supervisor can no longer spawn.
//!
//! `SIGCONT` is **not** needed. An earlier draft assumed a stopped process could not take a
//! pending `SIGKILL` and needed waking first; the measurement above shows the kill is
//! delivered and the process becomes a zombie either way. Sending `SIGCONT` would be
//! harmless but it is not included, because a step that does nothing is a step a reader has
//! to re-derive the reason for.
//!
//! # Termination sequence (§2.3)
//!
//! `SIGTERM` → wait `term_grace_ms` → `SIGKILL` → **wait for the exit**. The final wait is
//! the part this module makes unavoidable: [`Termination::terminate_and_reap`] does not
//! return until the child has been collected, or it returns an error saying why not. There is
//! no code path that signals and returns.

use std::collections::HashMap;
use std::io;
use std::time::{Duration, Instant};
use tokio::sync::Mutex;

/// §4.2 `FAILED_WORKER_UNRESPONSIVE`.
pub const UNRESPONSIVE: &str = "FAILED_WORKER_UNRESPONSIVE";

/// §2.3 defaults, from `ultron.toml`.
#[derive(Debug, Clone, Copy)]
pub struct HeartbeatConfig {
    /// §2.3: `heartbeat_interval_ms = 2000`.
    pub interval: Duration,
    /// §2.3: `heartbeat_timeout_ms = 6000`.
    pub timeout: Duration,
    /// §2.3: `term_grace_ms = 5000`.
    pub term_grace: Duration,
}

impl Default for HeartbeatConfig {
    fn default() -> Self {
        Self {
            interval: Duration::from_millis(2000),
            timeout: Duration::from_millis(6000),
            term_grace: Duration::from_millis(5000),
        }
    }
}

impl HeartbeatConfig {
    /// How long a `SIGSTOP`'d worker may survive: `timeout + term_grace`, which is what gate
    /// 9's `+ 1s` slack is measured against.
    pub fn worst_case_death(&self) -> Duration {
        self.timeout + self.term_grace
    }
}

/// How many missed windows kill a worker.
///
/// §2.3 states the rule directly as `now - last_heartbeat > heartbeat_timeout_ms`, so a
/// worker heartbeating every 2 s against a 6 s timeout dies on the 4th missed beat, not the
/// 3rd. This mirrors the stated rule rather than introducing a "missed beats" counter that
/// could disagree with it.
///
/// The task's acceptance says "a single missed window does not; two do" — that phrasing is
/// about a *timeout window* rather than a heartbeat interval: one timeout window (6 s) of
/// silence is the boundary and must not kill (the rule is strict `>`), while exceeding it
/// does. [`is_unresponsive`] implements exactly the §2.3 comparison so the two cannot drift.
pub fn is_unresponsive(now: Instant, last_heartbeat: Instant, timeout: Duration) -> bool {
    // `saturating_duration_since` rather than `-`: a monotonic clock guarantees ordering, but
    // a test that supplies an earlier `last_heartbeat` should not panic.
    now.saturating_duration_since(last_heartbeat) > timeout
}

/// Per-worker heartbeat state.
#[derive(Debug, Clone, Copy)]
pub struct HeartbeatState {
    pub pid: u32,
    pub last_heartbeat: Instant,
    pub started_at: Instant,
    /// Incremented every time a `HEARTBEAT` frame is accepted. Exposed because gate 9 wants
    /// to assert the worker *did* heartbeat before it was stopped, so the test does not
    /// accidentally prove that stopping an already-silent worker is detected.
    pub beats: u64,
}

/// Tracks heartbeats for every supervised worker.
#[derive(Debug, Default)]
pub struct HeartbeatMonitor {
    config: HeartbeatConfig,
    workers: Mutex<HashMap<u32, HeartbeatState>>,
}

impl HeartbeatMonitor {
    pub fn new(config: HeartbeatConfig) -> Self {
        Self {
            config,
            workers: Mutex::new(HashMap::new()),
        }
    }

    pub fn config(&self) -> HeartbeatConfig {
        self.config
    }

    /// Start tracking a worker. `last_heartbeat` is seeded to now so a worker is not declared
    /// dead before it has had a chance to send its first beat: `ready_timeout_ms` (up to
    /// 60 s for `a11y`) governs startup, not the heartbeat.
    pub async fn register(&self, pid: u32) {
        let now = Instant::now();
        self.workers.lock().await.insert(
            pid,
            HeartbeatState {
                pid,
                last_heartbeat: now,
                started_at: now,
                beats: 0,
            },
        );
    }

    pub async fn deregister(&self, pid: u32) {
        self.workers.lock().await.remove(&pid);
    }

    /// Record an accepted `HEARTBEAT` frame (`0x04`, §2.3).
    pub async fn record_beat(&self, pid: u32) {
        let mut workers = self.workers.lock().await;
        if let Some(state) = workers.get_mut(&pid) {
            state.last_heartbeat = Instant::now();
            state.beats += 1;
        }
    }

    pub async fn beats(&self, pid: u32) -> Option<u64> {
        self.workers.lock().await.get(&pid).map(|state| state.beats)
    }

    /// Which workers are past their timeout right now.
    ///
    /// Returns pids so the caller owns the termination, rather than killing from inside the
    /// monitor: a monitor that both decides and kills cannot be tested for the decision, and
    /// the loop in §2.3 says termination follows the *restart policy*, which the monitor does
    /// not know.
    pub async fn unresponsive(&self, now: Instant) -> Vec<u32> {
        let workers = self.workers.lock().await;
        workers
            .values()
            .filter(|state| is_unresponsive(now, state.last_heartbeat, self.config.timeout))
            .map(|state| state.pid)
            .collect()
    }
}

// ---------------------------------------------------------------------------
// Termination that cannot forget to reap
// ---------------------------------------------------------------------------

/// What happened to a worker we tried to stop.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Termination {
    /// Exited on `SIGTERM` within the grace period.
    ExitedOnTerm { status: i32 },
    /// Survived `SIGTERM`, was `SIGKILL`ed, and the kill was **collected**.
    KilledAfterGrace { status: i32 },
    /// Neither signal could be delivered because the pid is gone (already dead and possibly
    /// already reaped by another owner). Not success and not failure.
    AlreadyGone,
    /// We signalled but could not collect. **This is a failure**: the child is a zombie.
    /// Named explicitly so the caller cannot treat it as success.
    SignalledButNotReaped { stage: &'static str, reason: String },
}

impl Termination {
    /// Did the child actually leave the process table?
    pub fn is_reaped(&self) -> bool {
        matches!(
            self,
            Self::ExitedOnTerm { .. } | Self::KilledAfterGrace { .. }
        )
    }

    pub fn status(&self) -> Option<i32> {
        match self {
            Self::ExitedOnTerm { status } | Self::KilledAfterGrace { status } => Some(*status),
            _ => None,
        }
    }
}

/// Terminate a worker per §2.3 and **wait for its exit**.
///
/// Runs the blocking `waitpid` calls on a blocking thread so it does not stall the reactor:
/// the grace period can be seconds, and `SIGTERM` handling is not a poll loop.
pub async fn terminate_and_reap(pid: u32, term_grace: Duration) -> Termination {
    let pid_arg = pid as libc::pid_t;
    let grace = term_grace;

    // SIGTERM first, so a cooperative worker can flush and exit 0.
    if !deliver(pid_arg, libc::SIGTERM) {
        // ESRCH: already gone. Whether it was reaped is not something this call can
        // determine; report honestly rather than claiming a reap.
        return Termination::AlreadyGone;
    }

    match wait_with_timeout(pid_arg, grace).await {
        Ok(Some(status)) => return Termination::ExitedOnTerm { status },
        Ok(None) => { /* survived the grace period: fall through to SIGKILL */ }
        Err(reason) => {
            return Termination::SignalledButNotReaped {
                stage: "wait after SIGTERM",
                reason,
            }
        }
    }

    if !deliver(pid_arg, libc::SIGKILL) {
        // The process died between the timeout and this kill. Collect it instead of
        // reporting AlreadyGone: it is still our child and still a zombie if nobody waits.
        return match wait_with_timeout(pid_arg, Duration::from_secs(1)).await {
            Ok(Some(status)) => Termination::KilledAfterGrace { status },
            Ok(None) => Termination::SignalledButNotReaped {
                stage: "wait after SIGKILL (ESRCH path)",
                reason: "child did not become collectable within 1s".into(),
            },
            Err(reason) => Termination::SignalledButNotReaped {
                stage: "wait after SIGKILL (ESRCH path)",
                reason,
            },
        };
    }

    // THE WAIT THAT GATE 9 CHECKS. A stopped process that receives SIGKILL becomes a
    // zombie; this is the call that removes it from /proc.
    match wait_with_timeout(pid_arg, Duration::from_secs(2)).await {
        Ok(Some(status)) => Termination::KilledAfterGrace { status },
        Ok(None) => Termination::SignalledButNotReaped {
            stage: "wait after SIGKILL",
            reason: "child still not collectable 2s after SIGKILL".into(),
        },
        Err(reason) => Termination::SignalledButNotReaped {
            stage: "wait after SIGKILL",
            reason,
        },
    }
}

/// Send a signal. Returns **false** when the signal could not be delivered, which includes
/// `ESRCH` (no such process).
///
/// The polarity matters and an earlier draft had it inverted: returning `true` on `ESRCH`
/// makes the caller believe it signalled a live process, so it then reports
/// `AlreadyGone`-style success from a path that never sent anything.
fn deliver(pid: libc::pid_t, signal: libc::c_int) -> bool {
    let result = unsafe {
        // Safety: Calls kill(2) to send `signal` to process `pid`. The pid comes
        // from a tracked child process, so it refers to a process that existed
        // when registered. ESRCH (already exited) is handled gracefully below.
        libc::kill(pid, signal)
    };
    if result == 0 {
        return true;
    }
    let error = io::Error::last_os_error();
    if error.raw_os_error() == Some(libc::ESRCH) {
        return false;
    }
    // Any other errno (EPERM, EINVAL) means we did not deliver either. The caller's recovery
    // is the same -- collect what is collectable -- so this is reported as "not delivered".
    false
}

/// `waitpid` with a deadline, on a blocking thread.
///
/// `Ok(Some(status))` collected, `Ok(None)` timed out, `Err` a real failure.
async fn wait_with_timeout(
    pid: libc::pid_t,
    limit: Duration,
) -> Result<Option<i32>, String> {
    // Poll with WNOHANG on a blocking thread rather than SIGCHLD: a signal handler would race
    // every other waiter in the process, and this task exists because exit-status ownership
    // must have exactly one answer.
    let started = Instant::now();
    loop {
        let outcome = tokio::task::spawn_blocking(move || {
            let mut status = 0;
            let result = unsafe {
                // Safety: Calls waitpid(2) with WNOHANG on `pid` to check whether
                // the child has exited without blocking. Runs inside spawn_blocking
                // because waitpid may block the thread if the child is in certain
                // states. WNOHANG prevents indefinite blocking.
                libc::waitpid(pid, &mut status, libc::WNOHANG)
            };
            (result, status)
        })
        .await
        .map_err(|error| format!("blocking wait task failed: {error}"))?;

        let (result, status) = outcome;
        if result == 0 {
            // Still running.
            if started.elapsed() >= limit {
                return Ok(None);
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
            continue;
        }
        if result == -1 {
            let error = io::Error::last_os_error();
            return match error.raw_os_error() {
                // Not our child: another reaper collected it, or it was never ours. Report
                // the timeout rather than inventing a status.
                Some(libc::ECHILD) => Ok(None),
                Some(libc::EINTR) => Ok(None),
                _ => Err(error.to_string()),
            };
        }
        // Collected. Note this consumes the status: exactly one caller may do this, which is
        // why the monitor does not also call waitpid.
        return Ok(Some(status));
    }
}

/// Is a pid present in the process table at all? Used by gate 9's assertion helper.
///
/// Deliberately reports a zombie (`Z`) as **present**: the gate's whole point is that a
/// zombie is a failure, so "is it in /proc" must not treat `Z` as gone.
pub fn is_present(pid: u32) -> bool {
    std::path::Path::new(&format!("/proc/{pid}")).exists()
}

/// The state character from `/proc/<pid>/stat`, or `None` if gone.
pub fn process_state(pid: u32) -> Option<char> {
    let contents = std::fs::read_to_string(format!("/proc/{pid}/stat")).ok()?;
    // The comm field is parenthesised and may contain spaces and parentheses, so split on
    // the LAST ") " rather than the first ' '.
    contents
        .rsplit_once(") ")
        .and_then(|(_, rest)| rest.chars().next())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_timeout_window_of_silence_is_not_fatal_but_exceeding_it_is() {
        let timeout = Duration::from_millis(6000);
        let now = Instant::now();
        // Exactly at the boundary: §2.3 says "> timeout", so this must not kill.
        assert!(!is_unresponsive(now, now - timeout, timeout));
        // One millisecond past: fatal.
        assert!(is_unresponsive(now, now - timeout - Duration::from_millis(1), timeout));
        // A fresh heartbeat is fine.
        assert!(!is_unresponsive(now, now, timeout));
    }

    #[test]
    fn worst_case_death_matches_the_gate_budget() {
        let config = HeartbeatConfig::default();
        assert_eq!(config.interval, Duration::from_millis(2000));
        assert_eq!(config.timeout, Duration::from_millis(6000));
        assert_eq!(config.term_grace, Duration::from_millis(5000));
        // Gate 9 allows heartbeat_timeout + term_grace + 1s.
        assert_eq!(config.worst_case_death(), Duration::from_millis(11_000));
    }

    #[test]
    fn our_own_process_is_present_and_not_a_zombie() {
        let pid = std::process::id();
        assert!(is_present(pid));
        assert_ne!(process_state(pid), Some('Z'));
    }
}
