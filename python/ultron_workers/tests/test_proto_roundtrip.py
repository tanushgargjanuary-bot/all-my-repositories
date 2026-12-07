import json
from pathlib import Path

from ultron_workers.proto import (
    CapabilityProof,
    EffectCommitment,
    Intent,
    UltronToolCall,
)

VECTORS = Path(__file__).resolve().parents[3] / "tests" / "phase1" / "canonical_vectors"


def build_vector(name):
    if name == "empty":
        return UltronToolCall()
    if name == "optional_empty":
        return UltronToolCall(intent=Intent(rationale=""))
    if name == "standard":
        return UltronToolCall(
            intent=Intent(
                tool_name="echo.say",
                resource_uri="internal://echo",
                arguments_hash=bytes([0x11]) * 32,
                provenance=1,
                rationale="hello",
                dag_node_id="node-a",
                parent_intent_id="parent",
            ),
            proof=CapabilityProof(
                issuer_public_key=bytes([0x22]) * 32,
                signature=bytes([0x33]) * 64,
                policy_hash=bytes([0x44]) * 32,
                attenuation=[bytes([0x55]), bytes([0x66])],
            ),
            effect=EffectCommitment(
                pre_state_hash=bytes([0x77]) * 32,
                post_state_hash=bytes([0x88]) * 32,
                syscall_class=1,
                effectuation_tier="T0",
                estimated_duration_ns=500,
            ),
            nonce=bytes(range(16)),
            timestamp_ns=1,
            schema_version="ultron.v1",
        )
    if name == "negative":
        return UltronToolCall(
            intent=Intent(tool_name="n"),
            proof=CapabilityProof(),
            effect=EffectCommitment(estimated_duration_ns=-1),
            nonce=b"\x00",
            timestamp_ns=-1,
        )
    raise AssertionError(f"unknown vector: {name}")


def test_python_serialization_matches_all_fixed_vectors():
    metadata = json.loads((VECTORS / "canonical_vectors.json").read_text())
    assert len(metadata["vectors"]) == 4
    for item in metadata["vectors"]:
        encoded = build_vector(item["name"]).SerializeToString(deterministic=True)
        checked_in = (VECTORS / item["file"]).read_bytes()
        assert encoded == checked_in, f"Python serialization differs for {item['name']}"
        assert encoded.hex() == item["hex"], f"hex reference differs for {item['name']}"


def test_optional_empty_rationale_has_explicit_presence():
    call = build_vector("optional_empty")
    assert call.intent.HasField("rationale")
    assert call.SerializeToString(deterministic=True) == (VECTORS / "optional_empty.bin").read_bytes()
