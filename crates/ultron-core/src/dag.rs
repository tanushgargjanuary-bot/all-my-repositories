use crate::policy::{PolicyEngine, PolicyError};
use crate::signing::{derive_signing_key, sign, verify, SignatureError};
use cedar_policy::{Context, Decision, RestrictedExpression};
use ed25519_dalek::SigningKey;
use prost::Message;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::env;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::str::FromStr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use ultron_ipc::{FrameType, Ring};
use ultron_memory::{CommitRequest, EventRecord, KeyProvider, MemoryCommitter, MemoryError};
use ultron_proto::ultron::v1::{
    CapabilityProof, EffectCommitment, Intent, Outcome, Provenance, SyscallClass, UltronToolCall,
    UltronToolResult,
};
use zeroize::Zeroizing;

const RING_CAPACITY: u64 = 4096;
const WORKER_TIMEOUT: Duration = Duration::from_secs(2);
const MAX_ECHO_LENGTH: usize = 200;

#[derive(Debug)]
pub enum SpineError {
    Io(io::Error),
    Policy(PolicyError),
    Signature(SignatureError),
    Memory(MemoryError),
    Ring(String),
    Worker(String),
    Protocol(String),
    InvalidInput(String),
}

impl std::fmt::Display for SpineError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(error) => write!(formatter, "I/O error: {error}"),
            Self::Policy(error) => write!(formatter, "policy error: {error}"),
            Self::Signature(error) => write!(formatter, "signature error: {error}"),
            Self::Memory(error) => write!(formatter, "memory error: {error}"),
            Self::Ring(error) => write!(formatter, "ring error: {error}"),
            Self::Worker(error) => write!(formatter, "echo worker error: {error}"),
            Self::Protocol(error) => write!(formatter, "protocol error: {error}"),
            Self::InvalidInput(error) => write!(formatter, "invalid input: {error}"),
        }
    }
}

impl std::error::Error for SpineError {}

impl From<io::Error> for SpineError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

impl From<PolicyError> for SpineError {
    fn from(error: PolicyError) -> Self {
        Self::Policy(error)
    }
}

impl From<SignatureError> for SpineError {
    fn from(error: SignatureError) -> Self {
        Self::Signature(error)
    }
}

impl From<MemoryError> for SpineError {
    fn from(error: MemoryError) -> Self {
        Self::Memory(error)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SpineResult {
    pub text: String,
    pub causal_seq: i64,
}

struct RingDirectory {
    path: PathBuf,
}

impl RingDirectory {
    fn create() -> Result<Self, SpineError> {
        let timestamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| SpineError::Protocol(format!("system clock before epoch: {error}")))?
            .as_nanos();
        let path = env::temp_dir().join(format!("ultron-spine-{}-{timestamp}", std::process::id()));
        fs::create_dir(&path)?;
        Ok(Self { path })
    }

    fn down(&self) -> PathBuf {
        self.path.join("ring-down")
    }

    fn up(&self) -> PathBuf {
        self.path.join("ring-up")
    }
}

impl Drop for RingDirectory {
    fn drop(&mut self) {
        if let Err(error) = fs::remove_dir_all(&self.path) {
            tracing::warn!(path = %self.path.display(), %error, "could not remove temporary ring directory");
        }
    }
}

struct EventOnlyKeyProvider;

impl KeyProvider for EventOnlyKeyProvider {
    fn acquire_master_key(&self) -> Result<(), MemoryError> {
        // This path stores event hashes only and never creates encrypted beliefs.
        Ok(())
    }
}

struct EchoWorker {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<Result<(), SpineError>>>,
}

impl EchoWorker {
    fn start(
        directory: &RingDirectory,
        epoch: u64,
        policy_hash: [u8; 32],
    ) -> Result<Self, SpineError> {
        let down_path = directory.down();
        let up_path = directory.up();
        let stop = Arc::new(AtomicBool::new(false));
        let thread_stop = Arc::clone(&stop);
        let worker = thread::Builder::new()
            .name("ultron-echo".into())
            .spawn(move || run_echo_worker(down_path, up_path, epoch, policy_hash, thread_stop))?;
        Ok(Self {
            stop,
            thread: Some(worker),
        })
    }

    fn is_finished(&self) -> bool {
        self.thread.as_ref().is_some_and(JoinHandle::is_finished)
    }

    fn join(&mut self) -> Result<(), SpineError> {
        let Some(worker) = self.thread.take() else {
            return Ok(());
        };
        worker
            .join()
            .map_err(|_| SpineError::Worker("echo worker panicked".into()))?
    }
}

impl Drop for EchoWorker {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(worker) = self.thread.take() {
            let _ = worker.join();
        }
    }
}

fn sha256(bytes: &[u8]) -> Vec<u8> {
    Sha256::digest(bytes).to_vec()
}

fn monotonic_timestamp_ns() -> i64 {
    static ORIGIN: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();
    ORIGIN
        .get_or_init(Instant::now)
        .elapsed()
        .as_nanos()
        .max(1)
        .min(i64::MAX as u128) as i64
}

fn create_signing_key() -> Result<SigningKey, SpineError> {
    let mut seed = Zeroizing::new([0u8; 32]);
    File::open("/dev/urandom")?.read_exact(seed.as_mut())?;
    Ok(derive_signing_key(&mut seed))
}

fn authorize_echo(policy: &PolicyEngine) -> Result<(), SpineError> {
    let context_value = RestrictedExpression::from_str("\"user-typed\"")
        .map_err(|error| SpineError::Protocol(format!("invalid Cedar context value: {error}")))?;
    let context = Context::from_pairs([("provenance".to_owned(), context_value)])
        .map_err(|error| SpineError::Protocol(format!("invalid Cedar context: {error}")))?;
    let scheme = RestrictedExpression::from_str("\"internal\"")
        .map_err(|error| SpineError::Protocol(format!("invalid resource scheme: {error}")))?;
    let path = RestrictedExpression::from_str("\"/echo\"")
        .map_err(|error| SpineError::Protocol(format!("invalid resource path: {error}")))?;
    let attributes = HashMap::from([("scheme".to_owned(), scheme), ("path".to_owned(), path)]);
    let response = policy.authorize("echo.say", "internal://echo", attributes, context)?;
    if response.decision() != Decision::Allow {
        return Err(SpineError::Protocol("Cedar denied echo.say".into()));
    }
    Ok(())
}

fn run_echo_worker(
    down_path: PathBuf,
    up_path: PathBuf,
    epoch: u64,
    policy_hash: [u8; 32],
    stop: Arc<AtomicBool>,
) -> Result<(), SpineError> {
    let mut down = Ring::open(down_path).map_err(|error| SpineError::Ring(error.to_string()))?;
    let mut up = Ring::open(up_path).map_err(|error| SpineError::Ring(error.to_string()))?;
    if down.epoch() != epoch || up.epoch() != epoch {
        return Err(SpineError::Protocol("ring epoch mismatch".into()));
    }
    down.fill_consumer_pid();
    up.fill_producer_pid();

    loop {
        if stop.load(Ordering::Acquire) {
            return Ok(());
        }
        match down
            .try_pop()
            .map_err(|error| SpineError::Ring(error.to_string()))?
        {
            None => thread::sleep(Duration::from_micros(100)),
            Some((FrameType::Shutdown, _)) => return Ok(()),
            Some((FrameType::ToolCall, payload)) => {
                let result = handle_echo_call(&payload, &policy_hash)?;
                up.try_push(FrameType::ToolResult, &result)
                    .map_err(|error| SpineError::Ring(error.to_string()))?;
            }
            Some((frame_type, _)) => {
                return Err(SpineError::Protocol(format!(
                    "echo worker cannot handle {frame_type:?} frames"
                )))
            }
        }
    }
}

fn handle_echo_call(payload: &[u8], policy_hash: &[u8; 32]) -> Result<Vec<u8>, SpineError> {
    let call = UltronToolCall::decode(payload)
        .map_err(|error| SpineError::Protocol(format!("invalid TOOL_CALL: {error}")))?;
    let intent = call
        .intent
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("TOOL_CALL has no intent".into()))?;
    let proof = call
        .proof
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("TOOL_CALL has no proof".into()))?;
    let effect = call
        .effect
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("TOOL_CALL has no effect".into()))?;
    let text = intent
        .rationale
        .as_deref()
        .ok_or_else(|| SpineError::Protocol("echo text is absent".into()))?;

    if text.chars().count() > MAX_ECHO_LENGTH {
        return Err(SpineError::Protocol(
            "echo text exceeds the worker limit".into(),
        ));
    }
    if intent.tool_name != "echo.say"
        || intent.resource_uri != "internal://echo"
        || intent.provenance != Provenance::UserTyped as i32
        || call.schema_version != "ultron.v1"
        || call.nonce.len() != 16
        || proof.policy_hash.as_slice() != policy_hash
        || intent.arguments_hash != sha256(text.as_bytes())
        || effect.syscall_class != SyscallClass::Read as i32
        || effect.post_state_hash != sha256(text.as_bytes())
    {
        return Err(SpineError::Protocol(
            "TOOL_CALL failed echo scope or integrity checks".into(),
        ));
    }

    let public_key: [u8; 32] = proof
        .issuer_public_key
        .as_slice()
        .try_into()
        .map_err(|_| SpineError::Protocol("invalid Ed25519 public key length".into()))?;
    let signature: [u8; 64] = proof
        .signature
        .as_slice()
        .try_into()
        .map_err(|_| SpineError::Protocol("invalid Ed25519 signature length".into()))?;
    verify(
        &public_key,
        &signature,
        &intent.encode_to_vec(),
        &effect.encode_to_vec(),
        &call.nonce,
        call.timestamp_ns,
    )?;

    let started = Instant::now();
    let output_hash = sha256(text.as_bytes());
    let result = UltronToolResult {
        dag_node_id: intent.dag_node_id.clone().unwrap_or_default(),
        nonce: call.nonce,
        outcome: Outcome::Allowed as i32,
        actual_post_state_hash: output_hash.clone(),
        denial_reason: 0,
        duration_ns: started.elapsed().as_nanos().min(i64::MAX as u128) as i64,
        result_payload_hash: output_hash,
    };
    Ok(result.encode_to_vec())
}

fn pop_tool_result(ring: &mut Ring, worker: &EchoWorker) -> Result<Vec<u8>, SpineError> {
    let deadline = Instant::now() + WORKER_TIMEOUT;
    loop {
        if let Some((frame_type, payload)) = ring
            .try_pop()
            .map_err(|error| SpineError::Ring(error.to_string()))?
        {
            if frame_type != FrameType::ToolResult {
                return Err(SpineError::Protocol(format!(
                    "expected TOOL_RESULT frame, got {frame_type:?}"
                )));
            }
            return Ok(payload);
        }

        if worker.is_finished() {
            return Err(SpineError::Worker(
                "echo worker exited before replying".into(),
            ));
        }
        if Instant::now() >= deadline {
            return Err(SpineError::Worker(
                "timed out waiting for TOOL_RESULT".into(),
            ));
        }
        std::thread::sleep(Duration::from_micros(100));
    }
}

fn stop_echo_worker(down: &mut Ring, worker: &mut EchoWorker) -> Result<(), SpineError> {
    down.try_push(FrameType::Shutdown, &[])
        .map_err(|error| SpineError::Ring(error.to_string()))?;
    worker.join()
}

fn event_request(
    call: &UltronToolCall,
    proof: &CapabilityProof,
    timestamp_ns: i64,
) -> Result<CommitRequest, SpineError> {
    let intent = call
        .intent
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("spine call missing intent".into()))?;
    let effect = call
        .effect
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("spine call missing effect".into()))?;
    Ok(CommitRequest {
        event: EventRecord {
            dag_node_id: intent.dag_node_id.clone(),
            intent_hash: sha256(&intent.encode_to_vec()),
            proof_hash: sha256(&proof.encode_to_vec()),
            effect_pre_hash: Some(effect.pre_state_hash.clone()),
            effect_post_hash: Some(effect.post_state_hash.clone()),
            outcome: "ALLOWED".into(),
            timestamp_ns,
            provenance: "USER_TYPED".into(),
        },
        belief: None,
    })
}

pub async fn run_spine(input: &str, database: impl AsRef<Path>) -> Result<SpineResult, SpineError> {
    let started = Instant::now();
    let text = input.trim_end_matches(['\r', '\n']);
    if text.is_empty() {
        return Err(SpineError::InvalidInput("input line is empty".into()));
    }
    if text.chars().count() > MAX_ECHO_LENGTH {
        return Err(SpineError::InvalidInput(format!(
            "input exceeds {MAX_ECHO_LENGTH} characters"
        )));
    }

    let policy = PolicyEngine::embedded()?;
    authorize_echo(&policy)?;

    let timestamp_ns = monotonic_timestamp_ns();
    let node_id = format!("spine-{}-{timestamp_ns}", std::process::id());
    let nonce = {
        let mut bytes = [0u8; 16];
        File::open("/dev/urandom")?.read_exact(&mut bytes)?;
        bytes
    };
    let intent = Intent {
        tool_name: "echo.say".into(),
        resource_uri: "internal://echo".into(),
        arguments_hash: Sha256::digest(text.as_bytes()).to_vec(),
        provenance: Provenance::UserTyped as i32,
        rationale: Some(text.to_owned()),
        dag_node_id: Some(node_id),
        parent_intent_id: None,
    };
    let effect = EffectCommitment {
        pre_state_hash: sha256(b""),
        post_state_hash: sha256(text.as_bytes()),
        syscall_class: SyscallClass::Read as i32,
        effectuation_tier: String::new(),
        estimated_duration_ns: 0,
    };

    let signing_key = create_signing_key()?;
    let signed = sign(
        &signing_key,
        &intent.encode_to_vec(),
        &effect.encode_to_vec(),
        &nonce,
        timestamp_ns,
    )?;
    verify(
        &signed.issuer_public_key,
        &signed.signature,
        &intent.encode_to_vec(),
        &effect.encode_to_vec(),
        &nonce,
        timestamp_ns,
    )?;
    let proof = CapabilityProof {
        issuer_public_key: signed.issuer_public_key.to_vec(),
        signature: signed.signature.to_vec(),
        policy_hash: policy.policy_hash().to_vec(),
        attenuation: Vec::new(),
    };
    let call = UltronToolCall {
        intent: Some(intent),
        proof: Some(proof.clone()),
        effect: Some(effect),
        nonce: nonce.to_vec(),
        timestamp_ns,
        schema_version: "ultron.v1".into(),
    };

    let directory = RingDirectory::create()?;
    let mut down = Ring::create(directory.down(), RING_CAPACITY)
        .map_err(|error| SpineError::Ring(error.to_string()))?;
    let mut up = Ring::create(directory.up(), RING_CAPACITY)
        .map_err(|error| SpineError::Ring(error.to_string()))?;
    let epoch = 1;
    down.set_epoch(epoch)?;
    up.set_epoch(epoch)?;
    down.fill_producer_pid();
    up.fill_consumer_pid();

    let mut worker = EchoWorker::start(&directory, epoch, *policy.policy_hash())?;
    down.try_push(FrameType::ToolCall, &call.encode_to_vec())
        .map_err(|error| SpineError::Ring(error.to_string()))?;

    let response_bytes = pop_tool_result(&mut up, &worker)?;
    let response = UltronToolResult::decode(response_bytes.as_slice())
        .map_err(|error| SpineError::Protocol(format!("invalid TOOL_RESULT: {error}")))?;
    let expected_hash = sha256(text.as_bytes());
    let intent = call
        .intent
        .as_ref()
        .ok_or_else(|| SpineError::Protocol("spine call missing intent".into()))?;
    if response.dag_node_id != intent.dag_node_id.as_deref().unwrap_or_default()
        || response.nonce != call.nonce
        || response.outcome != Outcome::Allowed as i32
        || response.actual_post_state_hash != expected_hash
        || response.result_payload_hash != expected_hash
    {
        return Err(SpineError::Protocol(
            "TOOL_RESULT did not match the authorized echo call".into(),
        ));
    }
    stop_echo_worker(&mut down, &mut worker)?;

    let database = database.as_ref();
    if let Some(parent) = database.parent() {
        fs::create_dir_all(parent)?;
    }
    let committer = MemoryCommitter::open(database, &EventOnlyKeyProvider, 64)?;
    let receipt = committer
        .commit(event_request(
            &call,
            call.proof.as_ref().ok_or_else(|| {
                SpineError::Protocol("spine call missing proof".into())
            })?,
            timestamp_ns,
        )?)
        .await?;
    committer.shutdown().await?;

    tracing::info!(
        dag_node_id = %intent.dag_node_id.as_deref().unwrap_or_default(),
        causal_seq = receipt.causal_seq,
        duration_us = started.elapsed().as_micros() as u64,
        "spine call committed"
    );
    Ok(SpineResult {
        text: text.to_owned(),
        causal_seq: receipt.causal_seq,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn spine_smoke() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system clock after epoch")
            .as_nanos();
        let database = env::temp_dir().join(format!(
            "ultron-spine-smoke-{}-{stamp}.sqlite3",
            std::process::id()
        ));

        let result = run_spine("hello", &database)
            .await
            .expect("complete echo spine");
        assert_eq!(result.text, "hello");
        assert!(result.causal_seq > 0);

        let _ = fs::remove_file(&database);
        let _ = fs::remove_file(database.with_extension("sqlite3-wal"));
        let _ = fs::remove_file(database.with_extension("sqlite3-shm"));
    }
}
