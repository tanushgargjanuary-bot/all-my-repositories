use std::collections::HashSet;
use std::ffi::OsString;
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use ultron_supervisor::spawn::{SpawnError, WorkerHandle, WorkerSpec};
use ultron_supervisor::subreaper::{enable_child_subreaper, reap_adopted_children};

static TEST_LOCK: Mutex<()> = Mutex::new(());

fn python() -> OsString {
    std::env::var_os("ULTRON_PYTHON").unwrap_or_else(|| "python3".into())
}

fn python_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../python")
}

fn worker_spec(module: &str) -> WorkerSpec {
    WorkerSpec::new(python())
        .arg("-S")
        .arg("-m")
        .arg(module)
        .env("PYTHONPATH", python_root().into_os_string())
        .ready_timeout(Duration::from_secs(3))
        .term_grace(Duration::from_millis(300))
}

#[tokio::test]
async fn handoff_base_worker_announces_ready() {
    let _guard = TEST_LOCK.lock().expect("handoff test lock");
    let worker = WorkerHandle::spawn(worker_spec("ultron_workers.base"))
        .await
        .expect("base worker sends CONTROL READY");
    let status = worker.shutdown().await.expect("base worker shuts down");
    assert!(status.success());
}

#[tokio::test]
async fn handoff_100_children_ready_and_reaped() {
    let _guard = TEST_LOCK.lock().expect("handoff test lock");
    for _ in 0..100 {
        let worker = WorkerHandle::spawn(worker_spec("ultron_workers.echo"))
            .await
            .expect("worker sends CONTROL READY");
        let pid = worker.pid();
        let status = worker.shutdown().await.expect("worker shuts down cleanly");
        assert!(status.success());
        assert!(!PathBuf::from(format!("/proc/{pid}")).exists());
    }
}

#[tokio::test]
async fn handoff_never_ready_child_is_killed_within_timeout_and_grace() {
    let _guard = TEST_LOCK.lock().expect("handoff test lock");
    let timeout = Duration::from_millis(150);
    let started = Instant::now();
    let result = WorkerHandle::spawn(
        WorkerSpec::new(python())
            .arg("-S")
            .arg("-c")
            .arg("import time; time.sleep(30)")
            .env("PYTHONPATH", python_root().into_os_string())
            .ready_timeout(timeout)
            .term_grace(Duration::from_millis(300)),
    )
    .await;

    let error = match result {
        Err(error) => error,
        Ok(worker) => panic!("worker {} unexpectedly became ready", worker.pid()),
    };
    let pid = match error {
        SpawnError::ReadyTimeout { pid } => pid,
        other => panic!("expected READY timeout, received {other}"),
    };
    assert!(started.elapsed() < timeout + Duration::from_secs(2));
    assert!(!PathBuf::from(format!("/proc/{pid}")).exists());
}

#[tokio::test]
async fn handoff_detects_and_reaps_sigstop_child() {
    let _guard = TEST_LOCK.lock().expect("handoff test lock");
    let result = WorkerHandle::spawn(
        WorkerSpec::new(python())
            .arg("-S")
            .arg("-c")
            .arg("import os, signal; os.kill(os.getpid(), signal.SIGSTOP)")
            .env("PYTHONPATH", python_root().into_os_string())
            .ready_timeout(Duration::from_secs(2)),
    )
    .await;

    let error = match result {
        Err(error) => error,
        Ok(worker) => panic!("worker {} unexpectedly became ready", worker.pid()),
    };
    let pid = match error {
        SpawnError::Stopped { pid } => pid,
        other => panic!("expected stopped-worker error, received {other}"),
    };
    assert!(!PathBuf::from(format!("/proc/{pid}")).exists());
}

#[tokio::test]
async fn handoff_subreaper_adopts_and_reaps_grandchild() {
    let _guard = TEST_LOCK.lock().expect("handoff test lock");
    enable_child_subreaper().expect("enable child subreaper");
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .expect("system clock after epoch")
        .as_nanos();
    let pid_file =
        std::env::temp_dir().join(format!("ultron-grandchild-{}-{stamp}", std::process::id()));
    let script = format!(
        "import os, time; pid=os.fork(); \
         (time.sleep(0.25), os._exit(0)) if pid == 0 else \
         (open({:?}, 'w').write(str(pid)), os._exit(0))",
        pid_file.to_string_lossy()
    );
    let mut parent = Command::new(python())
        .arg("-S")
        .arg("-c")
        .arg(script)
        .spawn()
        .expect("spawn forking parent");
    let parent_pid = parent.id();
    let status = parent.wait().expect("wait for forking parent");
    assert!(status.success());

    let grandchild_pid = loop {
        if let Ok(value) = fs::read_to_string(&pid_file) {
            break value.parse::<u32>().expect("grandchild PID");
        }
        assert!(
            !PathBuf::from(format!("/proc/{parent_pid}")).exists(),
            "forking parent should exit before writing its child PID"
        );
        tokio::time::sleep(Duration::from_millis(5)).await;
    };
    let deadline = Instant::now() + Duration::from_secs(3);
    loop {
        let reaped = reap_adopted_children(&HashSet::new()).expect("reap adopted child");
        if reaped.contains(&grandchild_pid) {
            break;
        }
        assert!(Instant::now() < deadline, "grandchild was not reaped");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    assert!(!PathBuf::from(format!("/proc/{grandchild_pid}")).exists());
    fs::remove_file(pid_file).expect("remove child PID file");
}
