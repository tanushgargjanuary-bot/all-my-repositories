// Phase 3 (§2.6.1, §2.6.3): causal traversal and crypto-shred.
pub mod causal;
pub mod crypto_shred;
pub mod queue;
pub mod schema;

use rusqlite::{Connection, Transaction};
use std::fs::{File, OpenOptions};
use std::path::{Path, PathBuf};
use tokio::sync::{mpsc, oneshot};
use tokio::task::JoinHandle;

const MAX_BATCH_SIZE: usize = 64;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MemoryError {
    KeyringUnavailable,
    InvalidBatchSize(usize),
    LockHeld(PathBuf),
    Storage(String),
    QueueClosed,
    WorkerFailed(String),
}

impl std::fmt::Display for MemoryError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::KeyringUnavailable => write!(formatter, "E_KEYRING_UNAVAILABLE"),
            other => write!(formatter, "{other:?}"),
        }
    }
}

impl std::error::Error for MemoryError {}

pub trait KeyProvider: Send + Sync {
    fn acquire_master_key(&self) -> Result<(), MemoryError>;
}

#[derive(Debug, Clone)]
pub struct EventRecord {
    pub dag_node_id: Option<String>,
    pub intent_hash: Vec<u8>,
    pub proof_hash: Vec<u8>,
    pub effect_pre_hash: Option<Vec<u8>>,
    pub effect_post_hash: Option<Vec<u8>>,
    pub outcome: String,
    pub timestamp_ns: i64,
    pub provenance: String,
}

#[derive(Debug, Clone)]
pub struct BeliefRecord {
    pub proposition_hash: Vec<u8>,
    pub proposition_ciphertext: Vec<u8>,
    pub confidence: f64,
    pub precision: f64,
    pub decay_rate: f64,
    pub state: String,
    pub valid_from: i64,
    pub valid_to: Option<i64>,
    pub tx_from: i64,
    pub tx_to: Option<i64>,
    pub efe_current: Option<f64>,
    pub bald_pending: Option<f64>,
    pub crypto_key_id: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct CommitRequest {
    pub event: EventRecord,
    pub belief: Option<BeliefRecord>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CommitReceipt {
    pub event_id: i64,
    pub causal_seq: i64,
    pub belief_id: Option<i64>,
}

struct DbLock {
    path: PathBuf,
    _file: File,
}

impl DbLock {
    fn acquire(database: &Path) -> Result<Self, MemoryError> {
        let path = PathBuf::from(format!("{}.lock", database.display()));
        let file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(|error| {
                if error.kind() == std::io::ErrorKind::AlreadyExists {
                    MemoryError::LockHeld(path.clone())
                } else {
                    MemoryError::Storage(error.to_string())
                }
            })?;
        Ok(Self { path, _file: file })
    }
}

impl Drop for DbLock {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

pub struct MemoryCommitter {
    sender: mpsc::Sender<queue::Command>,
    worker: Option<JoinHandle<()>>,
    _lock: DbLock,
}

impl MemoryCommitter {
    pub fn open(
        database: impl AsRef<Path>,
        key_provider: &dyn KeyProvider,
        queue_capacity: usize,
    ) -> Result<Self, MemoryError> {
        key_provider.acquire_master_key()?;
        let lock = DbLock::acquire(database.as_ref())?;
        let connection = Connection::open(database).map_err(storage_error)?;
        schema::configure(&connection)?;
        schema::apply(&connection)?;
        Self::start(connection, lock, queue_capacity)
    }

    fn start(
        connection: Connection,
        lock: DbLock,
        queue_capacity: usize,
    ) -> Result<Self, MemoryError> {
        if queue_capacity == 0 {
            return Err(MemoryError::InvalidBatchSize(queue_capacity));
        }

        let next_seq = connection
            .query_row("SELECT COALESCE(MAX(causal_seq), 0) + 1 FROM events", [], |row| {
                row.get::<_, i64>(0)
            })
            .map_err(storage_error)?;
        let (sender, receiver) = mpsc::channel(queue_capacity);
        let worker = tokio::spawn(queue::run(connection, receiver, next_seq));
        Ok(Self {
            sender,
            worker: Some(worker),
            _lock: lock,
        })
    }

    pub async fn commit(
        &self,
        request: CommitRequest,
    ) -> Result<CommitReceipt, MemoryError> {
        let mut receipts = self.commit_batch(vec![request]).await?;
        Ok(receipts.remove(0))
    }

    pub async fn commit_batch(
        &self,
        requests: Vec<CommitRequest>,
    ) -> Result<Vec<CommitReceipt>, MemoryError> {
        if requests.is_empty() || requests.len() > MAX_BATCH_SIZE {
            return Err(MemoryError::InvalidBatchSize(requests.len()));
        }
        let (response, receiver) = oneshot::channel();
        self.sender
            .send(queue::Command { requests, response })
            .await
            .map_err(|_| MemoryError::QueueClosed)?;
        receiver.await.map_err(|_| MemoryError::QueueClosed)?
    }

    pub async fn shutdown(mut self) -> Result<(), MemoryError> {
        drop(self.sender);
        if let Some(worker) = self.worker.take() {
            worker
                .await
                .map_err(|error| MemoryError::WorkerFailed(error.to_string()))?;
        }
        Ok(())
    }
}

pub(crate) fn insert_batch(
    connection: &mut Connection,
    requests: Vec<CommitRequest>,
    next_seq: &mut i64,
) -> Result<Vec<CommitReceipt>, MemoryError> {
    if requests.is_empty() || requests.len() > MAX_BATCH_SIZE {
        return Err(MemoryError::InvalidBatchSize(requests.len()));
    }
    let transaction = connection.transaction().map_err(storage_error)?;
    let receipts = insert_in_transaction(&transaction, requests, next_seq)?;
    transaction.commit().map_err(storage_error)?;
    Ok(receipts)
}

fn insert_in_transaction(
    transaction: &Transaction<'_>,
    requests: Vec<CommitRequest>,
    next_seq: &mut i64,
) -> Result<Vec<CommitReceipt>, MemoryError> {
    let mut receipts = Vec::with_capacity(requests.len());
    for request in requests {
        let causal_seq = *next_seq;
        *next_seq = next_seq
            .checked_add(1)
            .ok_or_else(|| MemoryError::Storage("causal_seq exhausted".into()))?;

        transaction
            .execute(
                "INSERT INTO events (
                    causal_seq, dag_node_id, intent_hash, proof_hash,
                    effect_pre_hash, effect_post_hash, outcome, timestamp_ns, provenance
                 ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
                rusqlite::params![
                    causal_seq,
                    request.event.dag_node_id,
                    request.event.intent_hash,
                    request.event.proof_hash,
                    request.event.effect_pre_hash,
                    request.event.effect_post_hash,
                    request.event.outcome,
                    request.event.timestamp_ns,
                    request.event.provenance,
                ],
            )
            .map_err(storage_error)?;
        let event_id = transaction.last_insert_rowid();

        let belief_id = if let Some(belief) = request.belief {
            transaction
                .execute(
                    "INSERT INTO beliefs (
                        proposition_hash, proposition_ciphertext, confidence, precision,
                        decay_rate, state, valid_from, valid_to, tx_from, tx_to,
                        efe_current, bald_pending, source_event_id, crypto_key_id
                     ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14)",
                    rusqlite::params![
                        belief.proposition_hash,
                        belief.proposition_ciphertext,
                        belief.confidence,
                        belief.precision,
                        belief.decay_rate,
                        belief.state,
                        belief.valid_from,
                        belief.valid_to,
                        belief.tx_from,
                        belief.tx_to,
                        belief.efe_current,
                        belief.bald_pending,
                        event_id,
                        belief.crypto_key_id,
                    ],
                )
                .map_err(storage_error)?;
            Some(transaction.last_insert_rowid())
        } else {
            None
        };
        receipts.push(CommitReceipt {
            event_id,
            causal_seq,
            belief_id,
        });
    }
    Ok(receipts)
}

pub(crate) fn storage_error(error: rusqlite::Error) -> MemoryError {
    MemoryError::Storage(error.to_string())
}
