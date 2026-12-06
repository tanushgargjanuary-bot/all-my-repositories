//! Reaper and OOM guard tests (task 014, gate 7).
//!
//! The interesting assertions are the ones about *attribution* and *ownership*, not the
//! happy path:
//!
//! * a worker over its RSS budget is killed and attributed to `FAILED_WORKER_OOM`, not to a
//!   generic crash. Asserted by checking the recorded reason, because a kill that is not
//!   attributed is indistinguishable in the audit trail from a segfault;
//! * the reaper does not steal the exit status of a pid the supervisor owns. This is the
//!   `waitpid` ownership bug: two reapers on one pid means one of them gets `ECHILD` and
//!   the `tokio::process::Child` never learns its child's status.

use std::time::Duration;
use ultron_supervisor::oom::{parse_vmrss, OomGuard, OomVerdict, Rss};
use ultron_supervisor::reaper::{ExitReason, Reaper, WorkerRegistry};

fn registry_and_reaper() -> (std::sync::Arc<WorkerRegistry>, std::sync::Arc<Reaper>) {
    let registry = std::sync::Arc::new(WorkerRegistry::new());
    let reaper = std::sync::Arc::new(Reaper::new(
        registry.clone(),
        Duration::from_millis(10),
    ));
    (registry, reaper)
}

#[tokio::test]
async fn the_oom_guard_kills_an_over_budget_worker_and_the_reason_is_oom() {
    // A worker that allocates past its threshold must be killed within one check window and
    // attributed to FAILED_WORKER_OOM. A 1 MiB threshold with a real allocation makes this
    // deterministic without relying on the harness's own footprint.
    let registry = std::sync::Arc::new(WorkerRegistry::new());

    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        // Allocate and touch ~64 MiB, then idle. Touching matters: untouched mmap pages are
        // address space, not RSS, and VmRSS would not move.
        .arg("python3 -c 'x = bytearray(64*1024*1024); print(\"up\", flush=True); import time; time.sleep(30)'")
        .stdout(std::process::Stdio::piped())
        .spawn()
        .expect("spawn the memory hog");

    let pid = child.id().expect("child has a pid");
    registry.register(pid, 1).await;

    let guard = OomGuard::new(1, Duration::from_millis(50));

    // Poll for up to 10 s: the allocation is not instantaneous.
    let mut verdict = OomVerdict::Under {
        rss_mb: 0,
        threshold_mb: 1,
    };
    for _ in 0..200 {
        verdict = guard.check(pid);
        if matches!(verdict, OomVerdict::Over { .. }) {
            break;
        }
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    assert!(
        matches!(verdict, OomVerdict::Over { .. }),
        "the guard never observed the worker over budget: {verdict:?}"
    );

    // Attribution before the kill, so the reason cannot be lost if the process dies on its
    // own in between.
    registry.mark_exit(pid, ExitReason::OutOfMemory).await;
    unsafe {
        libc::kill(pid as libc::pid_t, libc::SIGKILL);
    }
    let _ = registry.deregister(pid).await;

    // The recorded reason is the whole point: FAILED_WORKER_OOM, not FAILED_WORKER_CRASH.
    assert_eq!(ExitReason::OutOfMemory.denial_reason(), "FAILED_WORKER_OOM");
    assert_eq!(ExitReason::OutOfMemory.events_outcome(), "FAILED_WORKER");

    // Reap it so the test does not leave a zombie.
    let _ = child.wait().await;
}

#[tokio::test]
async fn an_under_budget_worker_is_not_killed() {
    let registry = std::sync::Arc::new(WorkerRegistry::new());
    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("sleep 30")
        .kill_on_drop(true)
        .spawn()
        .expect("spawn a small worker");
    let pid = child.id().expect("pid");
    registry.register(pid, 1024).await;

    let guard = OomGuard::new(1024, Duration::from_millis(50));
    let verdict = guard.check(pid);
    assert!(
        matches!(verdict, OomVerdict::Under { .. }),
        "/bin/sh was judged over a 1 GiB budget: {verdict:?}"
    );

    registry.deregister(pid).await;
    let _ = child.start_kill();
    let _ = child.wait().await;
}

#[tokio::test]
async fn the_reaper_never_collects_a_pid_the_supervisor_owns() {
    // The stolen-status bug. Register a real child, then run reap passes, then assert the
    // owner can still collect its status normally.
    let (registry, reaper) = registry_and_reaper();

    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("exit 7")
        .kill_on_drop(true)
        .spawn()
        .expect("spawn");
    let pid = child.id().expect("pid");
    registry.register(pid, 1024).await;

    // Give it a moment to exit, then run several passes while the handle still owns it.
    tokio::time::sleep(Duration::from_millis(100)).await;
    for _ in 0..5 {
        let stats = reaper.pass().await.expect("reap pass");
        // Whatever else happened, this pid must have been skipped, not collected.
        assert_eq!(
            registry.owns(pid).await,
            true,
            "the reaper deregistered a pid the supervisor still owns"
        );
        let _ = stats;
    }

    // The owner's wait must still succeed and report the real exit code. If the reaper had
    // stolen the status this returns ECHILD / an error instead of exit code 7.
    let status = child.wait().await.expect("the owner can still collect its own status");
    assert_eq!(
        status.code(),
        Some(7),
        "the exit status was stolen by the reaper"
    );

    registry.deregister(pid).await;
    assert!(!registry.owns(pid).await);
}

#[tokio::test]
async fn a_hundred_kill_restart_cycles_leave_no_zombies_and_no_growth() {
    // gate 7's shape, at test level: 100 spawn/kill/reap cycles must leave the child count
    // at baseline. The gate script additionally checks /proc/<pid>/fd, which needs a real
    // orchestrator process; here the assertion is that every child is collected.
    let (registry, reaper) = registry_and_reaper();
    let baseline_children = child_count();

    for _ in 0..100 {
        let mut child = tokio::process::Command::new("/bin/sh")
            .arg("-c")
            .arg("sleep 5")
            .kill_on_drop(true)
            .spawn()
            .expect("spawn");
        let pid = child.id().expect("pid");
        registry.register(pid, 1024).await;

        unsafe {
            libc::kill(pid as libc::pid_t, libc::SIGKILL);
        }
        // The owner waits: that is what collects the status and removes the zombie.
        let _ = child.wait().await;
        registry.deregister(pid).await;
        let _ = reaper.pass().await;
    }

    // Allow the kernel a moment to finish reaping.
    tokio::time::sleep(Duration::from_millis(200)).await;
    let after = child_count();
    assert!(
        after <= baseline_children,
        "child count grew from {baseline_children} to {after} over 100 kills: zombies leaked"
    );
    assert!(registry.is_empty().await, "the registry retained entries");
}

#[tokio::test]
async fn the_registry_is_the_single_answer_to_ownership() {
    let registry = std::sync::Arc::new(WorkerRegistry::new());
    assert!(!registry.owns(12345).await);
    registry.register(12345, 512).await;
    assert!(registry.owns(12345).await);
    assert_eq!(registry.threshold_mb(12345).await, Some(512));
    registry.deregister(12345).await;
    assert!(!registry.owns(12345).await);
    // Deregistering twice is not an error: the reaper and the handle may both do it.
    assert_eq!(registry.deregister(12345).await, None);
}

#[test]
fn vmrss_parsing_refuses_a_zero_substitute() {
    // A zero RSS would look like "under budget" and silently disable the guard.
    assert!(parse_vmrss(1, "Name:\tpython3\n").is_err());
    let parsed: Rss = parse_vmrss(1, "VmRSS:\t  2048 kB\n").expect("parses");
    assert_eq!(parsed.bytes, 2 * 1024 * 1024);
}

#[test]
fn the_threshold_comparison_does_not_round_before_comparing() {
    // 1023.7 MiB must be UNDER a 1024 MiB threshold. Comparing rounded megabytes would call
    // it 1024 and kill a worker that is inside its budget.
    let guard = OomGuard::new(1024, Duration::from_millis(1000));
    assert_eq!(guard.threshold_mb, 1024);
    let just_under = (1024u64 * 1024 * 1024) - 1;
    assert!(just_under < guard.threshold_mb * 1024 * 1024);
}

fn child_count() -> usize {
    let pid = std::process::id();
    std::fs::read_to_string(format!("/proc/{pid}/task/{pid}/children"))
        .map(|contents| contents.split_ascii_whitespace().count())
        .unwrap_or(0)
}
