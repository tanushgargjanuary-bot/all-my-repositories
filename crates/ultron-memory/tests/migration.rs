use rusqlite::{params, Connection};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use ultron_memory::{
    BeliefRecord, CommitRequest, EventRecord, KeyProvider, MemoryCommitter, MemoryError,
};

struct AvailableKey;

impl KeyProvider for AvailableKey {
    fn acquire_master_key(&self) -> Result<(), MemoryError> {
        Ok(())
    }
}

struct MissingKey(AtomicUsize);

impl KeyProvider for MissingKey {
    fn acquire_master_key(&self) -> Result<(), MemoryError> {
        self.0.fetch_add(1, Ordering::SeqCst);
        Err(MemoryError::KeyringUnavailable)
    }
}

fn database_path(label: &str) -> PathBuf {
    std::env::temp_dir().join(format!(
        "ultron-memory-{label}-{}.sqlite",
        std::process::id()
    ))
}

fn cleanup(path: &PathBuf) {
    let _ = std::fs::remove_file(path);
    let _ = std::fs::remove_file(format!("{}.lock", path.display()));
    let _ = std::fs::remove_file(format!("{}-wal", path.display()));
    let _ = std::fs::remove_file(format!("{}-shm", path.display()));
}

fn event(outcome: &str, dag_node_id: Option<&str>, timestamp_ns: i64) -> EventRecord {
    EventRecord {
        dag_node_id: dag_node_id.map(str::to_owned),
        intent_hash: vec![1; 32],
        proof_hash: vec![2; 32],
        effect_pre_hash: None,
        effect_post_hash: None,
        outcome: outcome.to_owned(),
        timestamp_ns,
        provenance: "USER_TYPED".into(),
    }
}

fn belief(state: &str, tx_from: i64) -> BeliefRecord {
    BeliefRecord {
        proposition_hash: vec![3; 32],
        proposition_ciphertext: vec![4; 32],
        confidence: 0.8,
        precision: 1.0,
        decay_rate: 1.0,
        state: state.into(),
        valid_from: 100,
        valid_to: None,
        tx_from,
        tx_to: None,
        efe_current: None,
        bald_pending: None,
        crypto_key_id: vec![5; 32],
    }
}

#[tokio::test]
async fn migration_applies_and_writer_inserts_event_and_belief() {
    let path = database_path("migration");
    cleanup(&path);
    let writer = MemoryCommitter::open(&path, &AvailableKey, 8).unwrap();
    let receipt = writer
        .commit(CommitRequest {
            event: event("ALLOWED", Some("node-1"), 100),
            belief: Some(belief("ACTIVE", 100)),
        })
        .await
        .unwrap();
    assert_eq!(receipt.causal_seq, 1);
    assert!(receipt.belief_id.is_some());
    writer.shutdown().await.unwrap();

    let connection = Connection::open(&path).unwrap();
    let event_count: i64 = connection
        .query_row("SELECT COUNT(*) FROM events", [], |row| row.get(0))
        .unwrap();
    let belief_count: i64 = connection
        .query_row("SELECT COUNT(*) FROM beliefs", [], |row| row.get(0))
        .unwrap();
    assert_eq!(event_count, 1);
    assert_eq!(belief_count, 1);
    ultron_memory::schema::configure(&connection).unwrap();
    assert_eq!(
        connection
            .query_row("PRAGMA journal_mode", [], |row| row.get::<_, String>(0))
            .unwrap(),
        "wal"
    );
    assert_eq!(
        connection
            .query_row("PRAGMA synchronous", [], |row| row.get::<_, i64>(0))
            .unwrap(),
        2
    );
    assert_eq!(
        connection
            .query_row("PRAGMA foreign_keys", [], |row| row.get::<_, i64>(0))
            .unwrap(),
        1
    );
    assert_eq!(
        connection
            .query_row("PRAGMA secure_delete", [], |row| row.get::<_, i64>(0))
            .unwrap(),
        1
    );
    drop(connection);
    cleanup(&path);
}

#[tokio::test]
async fn migration_constraints_reject_invalid_event_and_duplicate_active_belief() {
    let path = database_path("constraints");
    cleanup(&path);
    let writer = MemoryCommitter::open(&path, &AvailableKey, 4).unwrap();
    writer.shutdown().await.unwrap();
    let connection = Connection::open(&path).unwrap();

    assert!(connection
        .execute(
            "INSERT INTO events (causal_seq, dag_node_id, intent_hash, proof_hash, outcome, timestamp_ns, provenance)
             VALUES (1, 'node', X'01', X'02', 'VOICE_TRANSCRIPT', 1, 'USER_TYPED')",
            [],
        )
        .is_err());
    assert!(connection
        .execute(
            "INSERT INTO events (causal_seq, dag_node_id, intent_hash, proof_hash, outcome, timestamp_ns, provenance)
             VALUES (1, NULL, X'01', X'02', 'ALLOWED', 1, 'USER_TYPED')",
            [],
        )
        .is_err());

    connection
        .execute(
            "INSERT INTO events (causal_seq, dag_node_id, intent_hash, proof_hash, outcome, timestamp_ns, provenance)
             VALUES (1, 'node', X'01', X'02', 'ALLOWED', 1, 'USER_TYPED')",
            [],
        )
        .unwrap();
    let insert_belief = |tx_from: i64| {
        connection.execute(
            "INSERT INTO beliefs (
                proposition_hash, proposition_ciphertext, confidence, precision, decay_rate,
                state, valid_from, tx_from, crypto_key_id
             ) VALUES (?1, X'01', 0.5, 1, 1, 'ACTIVE', 1, ?2, X'02')",
            params![vec![7u8; 32], tx_from],
        )
    };
    insert_belief(10).unwrap();
    assert!(insert_belief(11).is_err());
    drop(connection);
    cleanup(&path);
}

#[tokio::test]
async fn migration_rejects_belief_without_crypto_key_and_accepts_purged_state() {
    let path = database_path("crypto");
    cleanup(&path);
    let writer = MemoryCommitter::open(&path, &AvailableKey, 4).unwrap();
    writer.shutdown().await.unwrap();
    let connection = Connection::open(&path).unwrap();
    connection
        .execute(
            "INSERT INTO events (causal_seq, dag_node_id, intent_hash, proof_hash, outcome, timestamp_ns, provenance)
             VALUES (1, 'node', X'01', X'02', 'ALLOWED', 1, 'USER_TYPED')",
            [],
        )
        .unwrap();
    assert!(connection
        .execute(
            "INSERT INTO beliefs (
                proposition_hash, proposition_ciphertext, confidence, precision, decay_rate,
                state, valid_from, tx_from
             ) VALUES (X'01', X'02', 0.5, 1, 1, 'PURGED', 1, 1)",
            [],
        )
        .is_err());
    connection
        .execute(
            "INSERT INTO beliefs (
                proposition_hash, proposition_ciphertext, confidence, precision, decay_rate,
                state, valid_from, tx_from, crypto_key_id
             ) VALUES (X'01', X'02', 0.5, 1, 1, 'PURGED', 1, 1, X'03')",
            [],
        )
        .unwrap();
    drop(connection);
    cleanup(&path);
}

#[tokio::test]
async fn migration_keyring_failure_happens_before_database_or_queue_start() {
    let path = database_path("no-key");
    cleanup(&path);
    let provider = MissingKey(AtomicUsize::new(0));
    let result = MemoryCommitter::open(&path, &provider, 4);
    assert_eq!(result.err().unwrap(), MemoryError::KeyringUnavailable);
    assert_eq!(provider.0.load(Ordering::SeqCst), 1);
    assert!(!path.exists());
    assert!(!PathBuf::from(format!("{}.lock", path.display())).exists());
}

#[tokio::test]
async fn migration_monotonic_gappy_sequence() {
    let path = database_path("sequence");
    cleanup(&path);
    let writer = MemoryCommitter::open(&path, &AvailableKey, 8).unwrap();
    let first = writer
        .commit(CommitRequest {
            event: event("ALLOWED", Some("node-1"), 100),
            belief: None,
        })
        .await
        .unwrap();
    let failed = writer
        .commit_batch(vec![
            CommitRequest {
                event: event("ALLOWED", Some("node-2"), 101),
                belief: None,
            },
            CommitRequest {
                event: event("NOT_AN_OUTCOME", Some("node-3"), 102),
                belief: None,
            },
        ])
        .await;
    assert!(failed.is_err());
    let last = writer
        .commit(CommitRequest {
            event: event("ALLOWED", Some("node-4"), 103),
            belief: None,
        })
        .await
        .unwrap();
    assert!(last.causal_seq > first.causal_seq + 1);
    writer.shutdown().await.unwrap();

    let connection = Connection::open(&path).unwrap();
    let values = {
        let mut statement = connection
            .prepare("SELECT causal_seq FROM events ORDER BY causal_seq")
            .unwrap();
        statement
            .query_map([], |row| row.get::<_, i64>(0))
            .unwrap()
            .collect::<Result<Vec<_>, _>>()
            .unwrap()
    };
    assert_eq!(values, vec![first.causal_seq, last.causal_seq]);
    drop(connection);
    cleanup(&path);
}
