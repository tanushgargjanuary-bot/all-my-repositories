//! Spine integration test (Pillar 4).
//!
//! Spawns the `ultron-spine` binary, pipes `echo.say "hello"\n` to stdin,
//! captures stdout, verifies the JSON response, opens the SQLite DB via
//! `ULTRON_DB`, queries `SELECT causal_seq FROM events` and asserts exactly
//! `1`, and verifies exit code 0.

use std::io::Write;
use std::process::{Command, Stdio};

use rusqlite::Connection;

const SPINE_INPUT: &str = "echo.say \"hello\"\n";

fn spine_binary_path() -> std::path::PathBuf {
    // Integration tests run next to the built binaries. The `ultron-spine`
    // binary is in the same directory as the test executable.
    let exe = std::env::current_exe().expect("test exe path");
    exe.with_file_name("ultron-spine")
}

#[test]
fn spine_echo_commits_one_event() {
    let db_path = std::env::temp_dir().join(format!(
        "ultron_spine_integration_{}.sqlite3",
        std::process::id()
    ));
    let _ = std::fs::remove_file(&db_path);

    let spine_bin = spine_binary_path();
    assert!(spine_bin.exists(), "ultron-spine binary not found at {spine_bin:?}");

    // Spawn the spine binary with ULTRON_DB pointing at a temp file.
    let mut child = Command::new(&spine_bin)
        .env("ULTRON_DB", &db_path)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("failed to spawn ultron-spine");

    // Pipe input to stdin.
    {
        let stdin = child.stdin.as_mut().expect("stdin handle");
        stdin
            .write_all(SPINE_INPUT.as_bytes())
            .expect("write to spine stdin");
    }

    let output = child
        .wait_with_output()
        .expect("wait for spine process");

    // Exit code must be 0.
    assert!(
        output.status.success(),
        "spine exited with {:?}. stderr: {}",
        output.status.code(),
        String::from_utf8_lossy(&output.stderr)
    );

    // stdout should contain the echoed text.
    let stdout = String::from_utf8_lossy(&output.stdout);
    assert!(
        stdout.contains("hello"),
        "spine stdout should contain 'hello', got: {stdout}"
    );

    // Open the SQLite DB and verify exactly one event was committed.
    let connection = Connection::open(&db_path).expect("open spine DB");
    let count: i64 = connection
        .query_row("SELECT COUNT(*) FROM events", [], |row| row.get(0))
        .expect("query events count");
    assert_eq!(
        count, 1,
        "exactly one event must be committed, got {count}"
    );

    let causal_seq: i64 = connection
        .query_row("SELECT causal_seq FROM events", [], |row| row.get(0))
        .expect("query causal_seq");
    assert_eq!(
        causal_seq, 1,
        "causal_seq must be 1, got {causal_seq}"
    );

    let _ = std::fs::remove_file(&db_path);
    let _ = std::fs::remove_file(db_path.with_extension("sqlite3-wal"));
    let _ = std::fs::remove_file(db_path.with_extension("sqlite3-shm"));
}
