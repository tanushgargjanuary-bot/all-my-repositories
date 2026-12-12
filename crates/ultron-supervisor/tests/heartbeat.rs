//! Heartbeat timeout tests (task 015, gate 9).
//!
//! The acceptance criterion people read past is "and then `ps -o stat= -p <pid>` returns
//! empty within 1 s. A `Z` line is a failure." That is a test of *reaping*, not of killing.
//!
//! Measured on this host before writing any of this:
//!
//! ```text
//! SIGSTOP            -> state T
//! SIGKILL, no wait   -> state Z, /proc entry still present indefinitely
//! waitpid            -> /proc entry gone
//! ```
//!
//! So a supervisor can "kill" a stopped worker and still leave it in the process table
//! forever. `killed_worker_is_reaped_not_merely_signalled` is the test that distinguishes the
//! two, and it fails for a supervisor that signals and forgets.

use std::time::{Duration, Instant};
use ultron_supervisor::heartbeat::{
    is_present, is_unresponsive, process_state, terminate_and_reap, HeartbeatConfig,
    HeartbeatMonitor, Termination,
};

fn monitor() -> HeartbeatMonitor {
    HeartbeatMonitor::new(HeartbeatConfig {
        interval: Duration::from_millis(20),
        timeout: Duration::from_millis(60),
        term_grace: Duration::from_millis(100),
    })
}

#[tokio::test]
async fn heartbeats_at_the_interval_keep_a_worker_alive() {
    let monitor = monitor();
    monitor.register(1).await;

    // Beat faster than the timeout for longer than the timeout: never declared dead.
    for _ in 0..10 {
        tokio::time::sleep(Duration::from_millis(20)).await;
        monitor.record_beat(1).await;
        assert!(
            monitor.unresponsive(Instant::now()).await.is_empty(),
            "a heartbeating worker was declared unresponsive"
        );
    }
    assert_eq!(monitor.beats(1).await, Some(10));
}

#[tokio::test]
async fn a_single_silent_timeout_window_is_not_fatal_but_exceeding_it_is() {
    // §2.3: "> heartbeat_timeout_ms", so a worker still inside the window must NOT be killed.
    //
    // The boundary is tested against INJECTED instants, not by sleeping to it. An earlier
    // version slept exactly 60 ms against a 60 ms timeout and asserted "not yet
    // unresponsive": that is a race with the scheduler, and it failed in CI for the honest
    // reason that the sleep overshot. One cannot assert "strictly less than" by waiting for
    // roughly equal to.
    let bounded_monitor = monitor();
    bounded_monitor.register(2).await;

    let now = Instant::now();
    // Comfortably inside the window.
    assert!(
        !is_unresponsive(now, now - Duration::from_millis(30), Duration::from_millis(60)),
        "a worker still inside its timeout window was declared dead"
    );
    // Just inside the boundary.
    assert!(
        !is_unresponsive(
            now,
            now - Duration::from_millis(59),
            Duration::from_millis(60)
        ),
        "the boundary case killed a worker; §2.3 uses a strict '>'"
    );
    // Just past it.
    assert!(
        is_unresponsive(
            now,
            now - Duration::from_millis(61),
            Duration::from_millis(60)
        ),
        "a worker past its timeout window was not declared dead"
    );

    // And the async path agrees, with a margin wide enough not to race: silence for twice
    // the timeout must be detected.
    let monitor = monitor();
    monitor.register(2).await;
    tokio::time::sleep(Duration::from_millis(150)).await;
    assert_eq!(
        monitor.unresponsive(Instant::now()).await,
        vec![2],
        "a worker silent for 2.5x its timeout was not declared unresponsive"
    );
}

#[tokio::test]
async fn a_newly_registered_worker_is_not_immediately_dead() {
    // `a11y` has a 60 s ready_timeout; registering it and then checking too early must not
    // kill it, or startup and heartbeat would be conflated.
    let monitor = HeartbeatMonitor::new(HeartbeatConfig {
        interval: Duration::from_millis(2000),
        timeout: Duration::from_millis(6000),
        term_grace: Duration::from_millis(5000),
    });
    monitor.register(3).await;
    assert!(monitor.unresponsive(Instant::now()).await.is_empty());
    assert_eq!(monitor.beats(3).await, Some(0));
}

#[tokio::test]
async fn a_stopped_worker_is_killed_and_reaped() {
    // The core of gate 9, at test level.
    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("sleep 60")
        .kill_on_drop(true)
        .spawn()
        .expect("spawn");
    let pid = child.id().expect("pid");

    // Stop it, as a wedged worker would be.
    unsafe {
        libc::kill(pid as libc::pid_t, libc::SIGSTOP);
    }
    tokio::time::sleep(Duration::from_millis(50)).await;
    assert_eq!(process_state(pid), Some('T'), "the worker was not stopped");

    // terminate_and_reap must end with the pid gone from /proc, not merely signalled.
    let outcome = terminate_and_reap(pid, Duration::from_millis(50)).await;
    assert!(
        outcome.is_reaped(),
        "the worker was signalled but not reaped: {outcome:?}"
    );

    // /proc entry must be gone. This is the assertion a kill-and-forget supervisor fails.
    assert!(
        !is_present(pid),
        "the worker is still in /proc after termination; it is a zombie"
    );

    // The tokio handle must now report the exit rather than hanging.
    let _ = tokio::time::timeout(Duration::from_secs(2), child.wait()).await;
}

#[tokio::test]
async fn killed_worker_is_reaped_not_merely_signalled() {
    // The distinction gate 9 exists to make, asserted without the helper: kill directly and
    // confirm the zombie state appears, then reap and confirm it disappears. This documents
    // *why* the previous test's `!is_present` matters.
    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("sleep 60")
        .kill_on_drop(true)
        .spawn()
        .expect("spawn");
    let pid = child.id().expect("pid");

    unsafe {
        libc::kill(pid as libc::pid_t, libc::SIGSTOP);
        libc::kill(pid as libc::pid_t, libc::SIGKILL);
    }
    tokio::time::sleep(Duration::from_millis(200)).await;

    // Signalled: it is a zombie, still in /proc. If this assertion ever stops holding, the
    // kernel changed and gate 9's "Z is a failure" needs revisiting.
    assert_eq!(
        process_state(pid),
        Some('Z'),
        "a SIGKILL'd stopped child did not become a zombie; gate 9's premise changed"
    );
    assert!(is_present(pid), "a zombie should still be present in /proc");

    // Reaped: gone.
    let _ = child.wait().await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert!(
        !is_present(pid),
        "wait() did not remove the zombie from /proc"
    );
}

#[tokio::test]
async fn a_cooperative_worker_exits_on_term_without_a_kill() {
    // The grace path: a worker that handles SIGTERM must not be SIGKILLed.
    let mut child = tokio::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("trap 'exit 0' TERM; while true; do sleep 0.05; done")
        .kill_on_drop(true)
        .spawn()
        .expect("spawn");
    let pid = child.id().expect("pid");
    tokio::time::sleep(Duration::from_millis(100)).await;

    let outcome = terminate_and_reap(pid, Duration::from_millis(500)).await;
    assert!(
        matches!(outcome, Termination::ExitedOnTerm { .. }),
        "a cooperative worker was SIGKILLed instead of given its grace: {outcome:?}"
    );
    let _ = child.wait().await;
}

#[tokio::test]
async fn terminating_an_already_gone_pid_is_not_an_error() {
    // A pid that never existed: the caller must get a definite answer, not a hang.
    let outcome = terminate_and_reap(0x7FFF_FFF0, Duration::from_millis(10)).await;
    assert_eq!(
        outcome,
        Termination::AlreadyGone,
        "a nonexistent pid produced {outcome:?}"
    );
    assert!(!outcome.is_reaped());
}

#[test]
fn the_timeout_rule_is_the_one_in_the_blueprint() {
    let timeout = Duration::from_millis(6000);
    let now = Instant::now();
    assert!(!is_unresponsive(now, now - timeout, timeout));
    assert!(is_unresponsive(now, now - timeout - Duration::from_millis(1), timeout));
}
