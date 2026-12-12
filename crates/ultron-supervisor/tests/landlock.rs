use std::ffi::OsString;
use std::fs;
use std::path::PathBuf;
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use ultron_supervisor::{SandboxConfig, WorkerClass, WorkerHandle, WorkerSpec};

fn python() -> OsString {
    std::env::var_os("ULTRON_PYTHON").unwrap_or_else(|| "python3".into())
}

fn python_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../python")
}

#[test]
fn worker_rules_represent_the_blueprint_allowlists() {
    let voice = ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Voice));
    assert!(voice
        .read_allowlist
        .contains(&PathBuf::from("/dev/shm/ultron/models")));
    assert_eq!(voice.network_ports, [11434]);

    let a11y = ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::A11y));
    assert!(a11y.network_ports.is_empty());

    let cdp = ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Cdp));
    assert_eq!(cdp.network_ports, (9222..=9300).collect::<Vec<_>>());

    let subos = ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Subos));
    assert!(subos.read_allowlist.contains(&PathBuf::from("/proc")));
    assert!(subos
        .denied_paths
        .contains(&PathBuf::from("/proc/*/environ")));
    assert!(subos.ptrace);

    let memory = ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Memory));
    assert!(memory
        .read_allowlist
        .contains(&PathBuf::from("/dev/shm/ultron/db")));
    assert!(memory
        .write_allowlist
        .contains(&PathBuf::from("/dev/shm/ultron/db-wal")));

    let referee =
        ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Referee));
    assert!(referee
        .read_allowlist
        .contains(&PathBuf::from("/opt/cedar-spec")));
    assert!(referee
        .write_allowlist
        .contains(&PathBuf::from("/tmp/referee")));

    let gamescope =
        ultron_supervisor::sandbox::worker_rules(&SandboxConfig::new(WorkerClass::Gamescope));
    assert!(gamescope
        .read_allowlist
        .contains(&PathBuf::from("/opt/ultron/app")));
    assert!(gamescope
        .write_allowlist
        .contains(&PathBuf::from("/run/user/1000/gamescope")));
}

#[tokio::test]
async fn landlock_worker_confines_filesystem_writes() {
    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .expect("system clock after epoch")
        .as_nanos();
    let outside = std::env::temp_dir().join(format!(
        "ultron-landlock-outside-{}-{timestamp}",
        std::process::id()
    ));
    let debug = std::env::temp_dir().join(format!(
        "ultron-landlock-debug-{}-{timestamp}",
        std::process::id()
    ));
    let _ = fs::remove_file(&outside);
    fs::write(&debug, "").expect("create test diagnostics file");
    let script = r#"
import os
import sys
import time
from ultron_workers.base import CONTROL, READY_PAYLOAD, RingWriter
from ultron_workers.ring import RingReader

try:
    with open(os.environ["ULTRON_OUTSIDE_TEST"], "x") as output:
        output.write("outside")
    outside_denied = False
except PermissionError:
    outside_denied = True

try:
    with open(os.path.join(os.environ["TMPDIR"], "inside-allowlist"), "w") as output:
        output.write("inside")

    epoch = int(os.environ["ULTRON_RING_EPOCH"])
    with RingReader(os.environ["ULTRON_RING_DOWN"], epoch) as down:
        up = RingWriter(os.environ["ULTRON_RING_UP"], epoch)
        up.write_frame(CONTROL, READY_PAYLOAD)
        try:
            while True:
                frame = down.read_frame()
                if frame is not None:
                    frame_type = frame.type_id
                    if isinstance(frame.payload, memoryview):
                        frame.payload.release()
                    if frame_type == 0x07:
                        break
                time.sleep(0.0001)
        finally:
            up.close()

    with open(os.environ["ULTRON_LANDLOCK_DEBUG"], "w") as output:
        output.write(f"outside_denied={outside_denied}")
    sys.exit(0 if outside_denied else 9)
except Exception as error:
    with open(os.environ["ULTRON_LANDLOCK_DEBUG"], "w") as output:
        output.write(repr(error))
    raise
"#;

    let worker_result = WorkerHandle::spawn(
        WorkerSpec::new(python())
            .arg("-B")
            .arg("-S")
            .arg("-c")
            .arg(script)
            .env("PYTHONPATH", python_root().into_os_string())
            .env("ULTRON_OUTSIDE_TEST", outside.as_os_str().to_os_string())
            .env("ULTRON_LANDLOCK_DEBUG", debug.as_os_str().to_os_string())
            .sandbox(SandboxConfig::new(WorkerClass::A11y).allow_write(&debug))
            .ready_timeout(Duration::from_secs(3)),
    )
    .await;

    let worker = worker_result.unwrap_or_else(|error| {
        let detail = fs::read_to_string(&debug).unwrap_or_default();
        let _ = fs::remove_file(&debug);
        panic!("Landlock-confined worker failed to start: {error}; {detail}");
    });

    let status_result = worker.shutdown().await;
    let detail = fs::read_to_string(&debug).expect("worker wrote test diagnostics");
    let _ = fs::remove_file(&debug);
    let _ = fs::remove_file(&outside);
    let status = status_result.unwrap_or_else(|error| {
        panic!("worker failed after confinement checks: {error}; {detail}");
    });
    assert_eq!(detail, "outside_denied=True");
    assert!(status.success());
    assert!(
        !outside.exists(),
        "write outside the allowlist must be denied"
    );
}
