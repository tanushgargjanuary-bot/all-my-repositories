use prost::Message;
use rand_chacha::rand_core::{RngCore, SeedableRng};
use rand_chacha::ChaCha8Rng;
use std::collections::HashSet;
use std::fs;
use std::path::PathBuf;
use ultron_proto::ultron::v1::{CapabilityProof, EffectCommitment, Intent, UltronToolCall};

const VARIANT_COUNT: usize = 1000;
const OPTIONAL_STATES: [Option<&str>; 3] = [None, Some(""), Some("value")];
const I64_EDGES: [i64; 5] = [i64::MIN, -1, 0, 1, i64::MAX];
const BYTE_LENGTHS: [usize; 3] = [0, 1, 16];
const ATTENUATION_COUNTS: [usize; 3] = [0, 1, 3];

fn dump_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/phase1/canonical_dump")
}

fn entropy(rng: &mut ChaCha8Rng) -> [u8; 128] {
    let mut bytes = [0; 128];
    for word in bytes.chunks_exact_mut(4) {
        word.copy_from_slice(&rng.next_u32().to_le_bytes());
    }
    bytes
}

fn optional_value(code: usize) -> Option<String> {
    OPTIONAL_STATES[code].map(str::to_owned)
}

fn indexed_optional_value(code: usize, index: usize) -> Option<String> {
    optional_value(code).map(|value| {
        if value.is_empty() {
            value
        } else {
            format!("{value}-{index}")
        }
    })
}

fn variant(index: usize, rng: &mut ChaCha8Rng) -> UltronToolCall {
    let random = entropy(rng);
    let presence = index % 8;
    let optional_code = (index / 8) % 27;
    let option_states = [
        optional_code % 3,
        (optional_code / 3) % 3,
        (optional_code / 9) % 3,
    ];
    let byte_length = BYTE_LENGTHS[index % BYTE_LENGTHS.len()];
    let duration = I64_EDGES[(index / I64_EDGES.len()) % I64_EDGES.len()];
    let attenuation_count = ATTENUATION_COUNTS[(index / 216) % ATTENUATION_COUNTS.len()];

    let intent = (presence & 1 != 0).then(|| Intent {
        tool_name: format!("tool-{index}"),
        resource_uri: format!("internal://resource/{index}"),
        arguments_hash: random[16..16 + byte_length].to_vec(),
        provenance: (index % 6) as i32,
        rationale: optional_value(option_states[0]),
        dag_node_id: indexed_optional_value(option_states[1], index),
        parent_intent_id: indexed_optional_value(option_states[2], index),
    });

    let proof = (presence & 2 != 0).then(|| CapabilityProof {
        issuer_public_key: random[32..32 + byte_length].to_vec(),
        signature: random[48..48 + byte_length].to_vec(),
        policy_hash: random[64..64 + byte_length].to_vec(),
        attenuation: (0..attenuation_count)
            .map(|offset| {
                let start = 80 + offset * 16;
                random[start..start + byte_length].to_vec()
            })
            .collect(),
    });

    let effect = (presence & 4 != 0).then(|| EffectCommitment {
        pre_state_hash: random[16..16 + byte_length].to_vec(),
        post_state_hash: random[32..32 + byte_length].to_vec(),
        syscall_class: (index % 6) as i32,
        effectuation_tier: format!("T{}", index % 5),
        estimated_duration_ns: duration,
    });

    UltronToolCall {
        intent,
        proof,
        effect,
        nonce: random[..byte_length].to_vec(),
        timestamp_ns: I64_EDGES[index % I64_EDGES.len()],
        schema_version: format!("ultron.v1/{index}"),
    }
}

fn optional_presence_state(value: Option<&str>) -> usize {
    match value {
        None => 0,
        Some("") => 1,
        Some(_) => 2,
    }
}

fn assert_optional_presence_distinct(set: impl Fn(&mut Intent, Option<&str>)) {
    let serialized = OPTIONAL_STATES.map(|value| {
        let mut intent = Intent::default();
        set(&mut intent, value);
        UltronToolCall {
            intent: Some(intent),
            ..UltronToolCall::default()
        }
        .encode_to_vec()
    });
    assert_ne!(serialized[0], serialized[1]);
    assert_ne!(serialized[0], serialized[2]);
    assert_ne!(serialized[1], serialized[2]);
}

fn assert_variant_matrix(calls: &[UltronToolCall]) {
    assert_eq!(calls.len(), VARIANT_COUNT);
    let message_presence = calls
        .iter()
        .map(|call| {
            u8::from(call.intent.is_some())
                | (u8::from(call.proof.is_some()) << 1)
                | (u8::from(call.effect.is_some()) << 2)
        })
        .collect::<HashSet<_>>();
    assert_eq!(message_presence, (0..8).collect());

    for field in 0..3 {
        let states = calls
            .iter()
            .filter_map(|call| call.intent.as_ref())
            .map(|intent| {
                let value = match field {
                    0 => intent.rationale.as_deref(),
                    1 => intent.dag_node_id.as_deref(),
                    _ => intent.parent_intent_id.as_deref(),
                };
                optional_presence_state(value)
            })
            .collect::<HashSet<_>>();
        assert_eq!(states, (0..3).collect(), "optional string field {field}");
    }

    let attenuation_counts = calls
        .iter()
        .filter_map(|call| call.proof.as_ref())
        .map(|proof| proof.attenuation.len())
        .collect::<HashSet<_>>();
    assert_eq!(attenuation_counts, [0, 1, 3].into_iter().collect());
    for edge in I64_EDGES {
        assert!(calls.iter().any(|call| call.timestamp_ns == edge));
        assert!(calls.iter().any(|call| {
            call.effect
                .as_ref()
                .is_some_and(|effect| effect.estimated_duration_ns == edge)
        }));
    }
    for length in BYTE_LENGTHS {
        assert!(calls.iter().any(|call| call.nonce.len() == length));
    }
}

#[test]
fn canonical_parity_generates_1000_complete_variants_and_rust_dump() {
    assert_optional_presence_distinct(|intent, value| intent.rationale = value.map(str::to_owned));
    assert_optional_presence_distinct(|intent, value| {
        intent.dag_node_id = value.map(str::to_owned)
    });
    assert_optional_presence_distinct(|intent, value| {
        intent.parent_intent_id = value.map(str::to_owned)
    });

    let mut rng = ChaCha8Rng::from_seed([0x42; 32]);
    let calls = (0..VARIANT_COUNT)
        .map(|index| variant(index, &mut rng))
        .collect::<Vec<_>>();
    assert_variant_matrix(&calls);

    let output = dump_dir();
    fs::create_dir_all(&output).expect("create canonical parity dump directory");
    for (index, call) in calls.iter().enumerate() {
        fs::write(output.join(format!("{index}.bin")), call.encode_to_vec())
            .unwrap_or_else(|error| panic!("cannot write Rust dump {index}: {error}"));
    }
}
