use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use ultron_ipc::{FrameType, Ring};
use ultron_supervisor::{
    RestartPolicy, RestartSupervisor, SupervisorConfig, WorkerDefinition, WorkerSpec,
};

static TEST_LOCK: Mutex<()> = Mutex::new(());

fn python() -> OsString {
    std::env::var_os("ULTRON_PYTHON").unwrap_or_else(|| "python3".into())
}

fn python_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../python")
}

fn definition(name: &str, policy: RestartPolicy) -> WorkerDefinition {
    let python = python();
    let python_root = python_root();
    WorkerDefinition::new(name, policy, move || {
        WorkerSpec::new(python.clone())
            .arg("-S")
            .arg("-m")
            .arg("ultron_workers.echo")
            .env("PYTHONPATH", python_root.clone().into_os_string())
            .ready_timeout(Duration::from_secs(3))
    })
}

fn definitions() -> Vec<WorkerDefinition> {
    vec![
        definition("voice", RestartPolicy::OneForOne),
        definition("memory", RestartPolicy::OneForOne),
        definition("a11y", RestartPolicy::RestForOne),
        definition("cdp", RestartPolicy::RestForOne),
        definition("subos", RestartPolicy::OneForOne),
    ]
}

fn config(max_restarts: usize) -> SupervisorConfig {
    SupervisorConfig {
        max_restarts,
        window: Duration::from_secs(60),
        kill_timeout: Duration::from_millis(200),
    }
}

fn varint(mut value: usize) -> Vec<u8> {
    let mut encoded = Vec::new();
    while value > 0x7f {
        encoded.push((value as u8 & 0x7f) | 0x80);
        value >>= 7;
    }
    encoded.push(value as u8);
    encoded
}

fn bytes_field(number: u8, value: &[u8]) -> Vec<u8> {
    let mut field = varint((usize::from(number) << 3) | 2);
    field.extend(varint(value.len()));
    field.extend(value);
    field
}

fn echo_tool_call() -> Vec<u8> {
    let mut intent = Vec::new();
    intent.extend(bytes_field(1, b"echo.say"));
    intent.extend(bytes_field(2, b"internal://echo"));
    intent.extend(bytes_field(5, b"in-flight"));
    intent.extend(bytes_field(6, b"node-in-flight"));

    let mut proof = Vec::new();
    proof.extend(bytes_field(1, &[0; 32]));
    proof.extend(bytes_field(2, &[0; 64]));
    proof.extend(bytes_field(3, &[0; 32]));

    let mut call = Vec::new();
    call.extend(bytes_field(1, &intent));
    call.extend(bytes_field(2, &proof));
    call.extend(bytes_field(4, &[1; 16]));
    call
}

fn child_environment(pid: u32) -> Vec<u8> {
    fs::read(format!("/proc/{pid}/environ")).expect("read worker environment")
}

fn ring_path(pid: u32, variable: &str) -> PathBuf {
    let prefix = format!("{variable}=");
    let environment = child_environment(pid);
    let entry = environment
        .split(|byte| *byte == 0)
        .find(|entry| entry.starts_with(prefix.as_bytes()))
        .expect("worker ring path in environment");
    PathBuf::from(std::ffi::OsStr::from_bytes(&entry[prefix.len()..]))
}

fn enqueue_echo_call(pid: u32) {
    let mut down = Ring::open(ring_path(pid, "ULTRON_RING_DOWN")).expect("open worker down ring");
    down.try_push(FrameType::ToolCall, &echo_tool_call())
        .expect("enqueue in-flight echo call");
}

fn kill_worker(pid: u32) {
    let result = unsafe { libc::kill(pid as libc::pid_t, libc::SIGKILL) };
    if result == -1 {
        let error = io::Error::last_os_error();
        panic!("could not kill worker {pid}: {error}");
    }
}

#[tokio::test]
async fn restart_one_for_one_leaves_siblings_untouched() {
    let _guard = TEST_LOCK.lock().expect("restart test lock");
    let mut supervisor = RestartSupervisor::start(definitions(), config(5))
        .await
        .expect("start declared workers");
    let memory_pid = supervisor.worker_pid("memory").expect("memory PID");
    let voice_pid = supervisor.worker_pid("voice").expect("voice PID");
    kill_worker(voice_pid);

    let failure = supervisor
        .handle_failure("voice", "node-voice")
        .await
        .expect("restart one failed worker");

    assert_eq!(failure.restart_order, ["voice"]);
    assert_eq!(supervisor.worker_pid("memory"), Some(memory_pid));
    assert_ne!(supervisor.worker_pid("voice"), Some(voice_pid));
    assert_eq!(failure.state, "FAILED");
    assert_eq!(failure.reason, "FAILED_WORKER_CRASH");
}

#[tokio::test]
async fn restart_rest_for_one_preserves_memory_and_restarts_in_order() {
    let _guard = TEST_LOCK.lock().expect("restart test lock");
    let mut supervisor = RestartSupervisor::start(definitions(), config(5))
        .await
        .expect("start declared workers");
    let memory_pid = supervisor.worker_pid("memory").expect("memory PID");
    let old_pids =
        ["a11y", "cdp", "subos"].map(|name| supervisor.worker_pid(name).expect("worker PID"));
    kill_worker(old_pids[0]);

    let failure = supervisor
        .handle_failure("a11y", "node-a11y")
        .await
        .expect("restart failed worker and declared successors");

    assert_eq!(failure.restart_order, ["a11y", "cdp", "subos"]);
    assert_eq!(supervisor.worker_pid("memory"), Some(memory_pid));
    for (name, old_pid) in ["a11y", "cdp", "subos"].into_iter().zip(old_pids) {
        assert_ne!(supervisor.worker_pid(name), Some(old_pid));
    }
}

#[tokio::test]
async fn restart_gate_03_kill_during_call_restarts_under_200ms() {
    let _guard = TEST_LOCK.lock().expect("restart test lock");
    let orchestrator_pid = std::process::id();
    let mut supervisor = RestartSupervisor::start(
        vec![definition("echo", RestartPolicy::OneForOne)],
        config(5),
    )
    .await
    .expect("start echo worker");
    let old_pid = supervisor.worker_pid("echo").expect("echo PID");
    enqueue_echo_call(old_pid);
    let started = Instant::now();
    kill_worker(old_pid);

    let failure = supervisor
        .handle_failure("echo", "node-in-flight")
        .await
        .expect("restart echo worker");
    let elapsed = started.elapsed();

    assert!(
        elapsed < Duration::from_millis(200),
        "restart took {elapsed:?}"
    );
    assert_eq!(failure.state, "FAILED");
    assert_eq!(failure.reason, "FAILED_WORKER_CRASH");
    assert_ne!(supervisor.worker_pid("echo"), Some(old_pid));
    assert_eq!(std::process::id(), orchestrator_pid);
}

#[tokio::test]
async fn restart_storm_stops_worker_after_configured_limit() {
    let _guard = TEST_LOCK.lock().expect("restart test lock");
    let mut supervisor = RestartSupervisor::start(
        vec![definition("echo", RestartPolicy::OneForOne)],
        config(2),
    )
    .await
    .expect("start echo worker");

    let first_pid = supervisor.worker_pid("echo").expect("echo PID");
    kill_worker(first_pid);
    supervisor
        .handle_failure("echo", "node-1")
        .await
        .expect("first restart");
    let second_pid = supervisor.worker_pid("echo").expect("restarted echo PID");
    kill_worker(second_pid);
    supervisor
        .handle_failure("echo", "node-2")
        .await
        .expect("second restart");
    let third_pid = supervisor.worker_pid("echo").expect("restarted echo PID");
    kill_worker(third_pid);
    let failure = supervisor
        .handle_failure("echo", "node-3")
        .await
        .expect("restart storm stops worker");

    assert_eq!(failure.stopped_workers, ["echo"]);
    assert_eq!(supervisor.worker_pid("echo"), None);
}
