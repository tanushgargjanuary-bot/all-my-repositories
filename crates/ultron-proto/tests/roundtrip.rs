use prost::Message;
use std::fs;
use std::path::PathBuf;
use ultron_proto::ultron::v1::{
    CapabilityProof, EffectCommitment, Intent, Provenance, SyscallClass, UltronToolCall,
};

fn vectors_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/phase1/canonical_vectors")
}

fn vector(name: &str) -> UltronToolCall {
    match name {
        "empty" => UltronToolCall::default(),
        "optional_empty" => UltronToolCall {
            intent: Some(Intent {
                rationale: Some(String::new()),
                ..Intent::default()
            }),
            ..UltronToolCall::default()
        },
        "standard" => UltronToolCall {
            intent: Some(Intent {
                tool_name: "echo.say".into(),
                resource_uri: "internal://echo".into(),
                arguments_hash: vec![0x11; 32],
                provenance: Provenance::UserTyped as i32,
                rationale: Some("hello".into()),
                dag_node_id: Some("node-a".into()),
                parent_intent_id: Some("parent".into()),
            }),
            proof: Some(CapabilityProof {
                issuer_public_key: vec![0x22; 32],
                signature: vec![0x33; 64],
                policy_hash: vec![0x44; 32],
                attenuation: vec![vec![0x55], vec![0x66]],
            }),
            effect: Some(EffectCommitment {
                pre_state_hash: vec![0x77; 32],
                post_state_hash: vec![0x88; 32],
                syscall_class: SyscallClass::Read as i32,
                effectuation_tier: "T0".into(),
                estimated_duration_ns: 500,
            }),
            nonce: (0u8..16).collect(),
            timestamp_ns: 1,
            schema_version: "ultron.v1".into(),
        },
        "negative" => UltronToolCall {
            intent: Some(Intent {
                tool_name: "n".into(),
                ..Intent::default()
            }),
            proof: Some(CapabilityProof::default()),
            effect: Some(EffectCommitment {
                estimated_duration_ns: -1,
                ..EffectCommitment::default()
            }),
            nonce: vec![0],
            timestamp_ns: -1,
            ..UltronToolCall::default()
        },
        _ => panic!("unknown vector {name}"),
    }
}

#[test]
fn roundtrip_vectors_match_shared_bytes() {
    for name in ["empty", "optional_empty", "standard", "negative"] {
        let expected = fs::read(vectors_dir().join(format!("{name}.bin")))
            .unwrap_or_else(|error| panic!("cannot read {name} vector: {error}"));
        let encoded = vector(name).encode_to_vec();
        assert_eq!(encoded, expected, "Rust serialization differs for {name}");
        let decoded = UltronToolCall::decode(expected.as_slice()).unwrap();
        assert_eq!(decoded.encode_to_vec(), expected, "decode/encode differs for {name}");
    }
}

#[test]
fn optional_empty_string_keeps_presence() {
    let bytes = vector("optional_empty").encode_to_vec();
    let decoded = UltronToolCall::decode(bytes.as_slice()).unwrap();
    assert_eq!(
        decoded.intent.unwrap().rationale,
        Some(String::new()),
        "present-but-empty rationale must not be collapsed to absent"
    );
}
