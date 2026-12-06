//! The OOM guard (task 014, §2.3, gate 7).
//!
//! §2.3: "Every `oom_check_interval_ms`, read `/proc/[pid]/status`, check `VmRSS`, kill if
//! exceeds `oom_threshold_mb`."
//!
//! # Three approaches, and why this one
//!
//! **cgroup v2 `memory.max`** is the mechanism the kernel prefers: the kill is done by the
//! kernel, it cannot be missed, and it has no polling cost. It is rejected here for two
//! reasons that are specific to this task rather than general taste. First, it moves the
//! attribution out of reach: the kernel kills the process, and the supervisor learns about
//! it as an ordinary `SIGKILL` exit, which is exactly the "generic crash" the acceptance
//! criteria say must not happen — `FAILED_WORKER_OOM` would have to be inferred from a
//! histogram delta, if this kernel has `memory_events` at all. Second, delegating a cgroup
//! requires the orchestrator to own a subtree it can write to, which is a deployment
//! assumption §2.3 does not make and gate 7 cannot establish.
//!
//! **A watchdog thread per worker** would give the tightest latency (block on
//! `waitid`, no polling) but costs a thread and a stack per worker, and it reintroduces the
//! exit-status ownership problem this task is already fighting: the watchdog would need to
//! `waitpid` the worker to know it died, competing with `tokio::process::Child`.
//!
//! **Polling `/proc/<pid>/status`** costs one read per interval per worker and keeps the
//! attribution in the supervisor, which is what the acceptance criteria actually require.
//! It is chosen. The cost is real and stated: up to one `oom_check_interval_ms` of delay
//! before an over-budget worker is killed, during which it can allocate more. §2.3 accepts
//! that window by specifying the interval, and the interval is configurable.
//!
//! # Reading `VmRSS` without trusting it
//!
//! `VmRSS` is a *snapshot of resident pages*, and it is the number the blueprint names, so
//! it is what is used. Two honest limitations are recorded rather than papered over:
//!
//! * shared pages count in every process that maps them, so ten workers using the same
//!   200 MiB model each report 200 MiB of RSS while costing 200 MiB in total. A threshold
//!   set from RSS therefore over-estimates memory for shared workloads.
//! * `VmRSS` can lag the allocator: a `malloc` that has not been touched costs address
//!   space, not resident pages, so a worker can be far over its *virtual* budget and under
//!   its RSS one. That is the direction that matters least for an OOM guard (touching the
//!   pages is what causes pressure) but it means the guard tracks pressure, not intent.
//!
//! If `/proc/<pid>/status` cannot be read, the guard does **not** kill. A pid that has
//! exited is normal (`NotFound`), and killing on a read failure would make the guard a
//! random killer under load. The failure is reported so the caller can distinguish "under
//! budget" from "could not tell".

use std::io;
use std::time::Duration;

/// One RSS reading.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rss {
    pub pid: u32,
    /// Resident set size in bytes. Parsed from `VmRSS`, which the kernel reports in kB.
    pub bytes: u64,
}

impl Rss {
    pub fn megabytes(&self) -> u64 {
        self.bytes / (1024 * 1024)
    }
}

#[derive(Debug)]
pub enum OomError {
    /// The process is gone. Not an error condition for the guard: it means somebody else
    /// already handled it.
    Gone { pid: u32 },
    Io(io::Error),
    /// `/proc/<pid>/status` was readable but had no `VmRSS` line, or a malformed one.
    /// Reported rather than treated as zero: a zero reading would look like "under budget"
    /// and silently disable the guard for that worker.
    Unreadable { pid: u32, reason: String },
}

impl std::fmt::Display for OomError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Gone { pid } => write!(f, "worker {pid} is gone"),
            Self::Io(error) => write!(f, "OOM guard I/O error: {error}"),
            Self::Unreadable { pid, reason } => {
                write!(f, "could not read VmRSS for worker {pid}: {reason}")
            }
        }
    }
}

impl std::error::Error for OomError {}

/// Read `VmRSS` for one pid.
pub fn read_rss(pid: u32) -> Result<Rss, OomError> {
    let path = format!("/proc/{pid}/status");
    let contents = match std::fs::read_to_string(&path) {
        Ok(contents) => contents,
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            return Err(OomError::Gone { pid })
        }
        Err(error) => return Err(OomError::Io(error)),
    };
    parse_vmrss(pid, &contents)
}

/// Parse the `VmRSS:` line out of a `/proc/<pid>/status` body.
///
/// Split out so it can be tested against a captured body without a live process, and so a
/// kernel that renames the field is a test failure rather than a silent zero.
pub fn parse_vmrss(pid: u32, status: &str) -> Result<Rss, OomError> {
    for line in status.lines() {
        let Some(rest) = line.strip_prefix("VmRSS:") else {
            continue;
        };
        // Format: "VmRSS:\t   12345 kB"
        let mut fields = rest.split_ascii_whitespace();
        let value = fields.next().ok_or_else(|| OomError::Unreadable {
            pid,
            reason: "VmRSS line has no value".into(),
        })?;
        let kilobytes: u64 = value.parse().map_err(|_| OomError::Unreadable {
            pid,
            reason: format!("VmRSS value {value:?} is not an integer"),
        })?;
        let unit = fields.next().unwrap_or("kB");
        // The kernel always reports kB here; refuse anything else rather than guessing,
        // because a MiB/kB mix-up makes the threshold off by 1024x.
        if !unit.eq_ignore_ascii_case("kB") {
            return Err(OomError::Unreadable {
                pid,
                reason: format!("VmRSS unit {unit:?} is not kB"),
            });
        }
        return Ok(Rss {
            pid,
            bytes: kilobytes.saturating_mul(1024),
        });
    }
    Err(OomError::Unreadable {
        pid,
        reason: "no VmRSS line".into(),
    })
}

/// The guard.
#[derive(Debug, Clone, Copy)]
pub struct OomGuard {
    pub threshold_mb: u64,
    pub check_interval: Duration,
}

/// What the guard decided.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OomVerdict {
    Under { rss_mb: u64, threshold_mb: u64 },
    /// Over budget. The caller must record `ExitReason::OutOfMemory` **before** killing, so
    /// the death is attributed to OOM rather than to a crash.
    Over { rss_mb: u64, threshold_mb: u64 },
    /// Could not read the pid. The caller should decide whether that means the worker is
    /// gone (usually) or the guard is blind (rarely).
    Unreadable { reason: String },
    Gone,
}

impl OomGuard {
    pub fn new(threshold_mb: u64, check_interval: Duration) -> Self {
        Self {
            threshold_mb,
            check_interval,
        }
    }

    /// One check.
    ///
    /// Compares on bytes rather than on rounded megabytes. A threshold of 1024 MiB and a
    /// reading of 1023.7 MiB must be *under*; rounding first would call it 1024 and kill.
    pub fn check(&self, pid: u32) -> OomVerdict {
        match read_rss(pid) {
            Ok(rss) => {
                let threshold_bytes = self.threshold_mb.saturating_mul(1024 * 1024);
                if rss.bytes > threshold_bytes {
                    OomVerdict::Over {
                        rss_mb: rss.megabytes(),
                        threshold_mb: self.threshold_mb,
                    }
                } else {
                    OomVerdict::Under {
                        rss_mb: rss.megabytes(),
                        threshold_mb: self.threshold_mb,
                    }
                }
            }
            Err(OomError::Gone { .. }) => OomVerdict::Gone,
            Err(OomError::Unreadable { reason, .. }) => OomVerdict::Unreadable { reason },
            Err(OomError::Io(error)) => OomVerdict::Unreadable {
                reason: error.to_string(),
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_the_kernel_format() {
        let body = "Name:\tpython3\nVmPeak:\t 2000000 kB\nVmRSS:\t  102400 kB\nThreads:\t4\n";
        let rss = parse_vmrss(42, body).expect("parses");
        assert_eq!(rss.pid, 42);
        assert_eq!(rss.bytes, 102_400 * 1024);
        assert_eq!(rss.megabytes(), 100);
    }

    #[test]
    fn a_missing_vmrss_line_is_an_error_not_a_zero() {
        // A zero would read as "under budget" and disable the guard silently.
        let body = "Name:\tpython3\nVmPeak:\t 2000 kB\n";
        assert!(matches!(
            parse_vmrss(1, body),
            Err(OomError::Unreadable { .. })
        ));
    }

    #[test]
    fn a_wrong_unit_is_refused_rather_than_assumed() {
        let body = "VmRSS:\t  100 MiB\n";
        assert!(matches!(
            parse_vmrss(1, body),
            Err(OomError::Unreadable { .. })
        ));
    }

    #[test]
    fn this_process_has_a_readable_rss() {
        let rss = read_rss(std::process::id()).expect("our own VmRSS is readable");
        assert!(rss.bytes > 0);
    }

    #[test]
    fn a_garbage_pid_is_reported_gone_not_crashing() {
        // Pid 0 is never a real /proc entry.
        assert!(matches!(read_rss(0), Err(OomError::Gone { .. }) | Err(OomError::Io(_))));
    }
}
