use ed25519_dalek::{Signature, Signer, SigningKey, VerifyingKey};
use sha2::{Digest, Sha256};
use zeroize::{Zeroize, Zeroizing};

pub const DENIAL_PROOF_BAD_SIGNATURE: &str = "DENIAL_PROOF_BAD_SIGNATURE";
const NONCE_LENGTH: usize = 16;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SignatureError {
    InvalidNonceLength(usize),
    BadSignature,
}

impl std::fmt::Display for SignatureError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InvalidNonceLength(length) => {
                write!(formatter, "expected a {NONCE_LENGTH}-byte nonce, got {length}")
            }
            Self::BadSignature => formatter.write_str(DENIAL_PROOF_BAD_SIGNATURE),
        }
    }
}

impl std::error::Error for SignatureError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SignedProof {
    pub issuer_public_key: [u8; 32],
    pub signature: [u8; 64],
}

pub fn derive_signing_key(seed: &mut Zeroizing<[u8; 32]>) -> SigningKey {
    let signing_key = SigningKey::from_bytes(&seed);
    seed.zeroize();
    signing_key
}

pub fn signature_input(
    intent_bytes: &[u8],
    effect_bytes: &[u8],
    nonce: &[u8],
    timestamp_ns: i64,
) -> Result<[u8; 32], SignatureError> {
    if nonce.len() != NONCE_LENGTH {
        return Err(SignatureError::InvalidNonceLength(nonce.len()));
    }
    let mut digest = Sha256::new();
    digest.update(b"ultron.v1");
    digest.update([0]);
    digest.update(intent_bytes);
    digest.update([0]);
    digest.update(effect_bytes);
    digest.update([0]);
    digest.update(nonce);
    digest.update([0]);
    digest.update(timestamp_ns.to_be_bytes());
    Ok(digest.finalize().into())
}

pub fn sign(
    signing_key: &SigningKey,
    intent_bytes: &[u8],
    effect_bytes: &[u8],
    nonce: &[u8],
    timestamp_ns: i64,
) -> Result<SignedProof, SignatureError> {
    let payload = signature_input(intent_bytes, effect_bytes, nonce, timestamp_ns)?;
    let signature = signing_key.sign(&payload).to_bytes();
    Ok(SignedProof {
        issuer_public_key: signing_key.verifying_key().to_bytes(),
        signature,
    })
}

pub fn verify(
    public_key: &[u8; 32],
    signature: &[u8; 64],
    intent_bytes: &[u8],
    effect_bytes: &[u8],
    nonce: &[u8],
    timestamp_ns: i64,
) -> Result<(), SignatureError> {
    let payload = signature_input(intent_bytes, effect_bytes, nonce, timestamp_ns)?;
    let verifying_key =
        VerifyingKey::from_bytes(public_key).map_err(|_| SignatureError::BadSignature)?;
    verifying_key
        .verify_strict(&payload, &Signature::from_bytes(signature))
        .map_err(|_| SignatureError::BadSignature)
}
