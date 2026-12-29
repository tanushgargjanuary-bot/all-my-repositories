import hashlib
from pathlib import Path

from ultron_workers.proto import (
    CapabilityProof,
    EffectCommitment,
    Intent,
    UltronToolCall,
)

VARIANT_COUNT = 1000
I64_EDGES = [-(1 << 63), -1, 0, 1, (1 << 63) - 1]
BYTE_LENGTHS = [0, 1, 16]
ATTENUATION_COUNTS = [0, 1, 3]
OPTIONAL_VALUES = [None, "", "value"]
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DUMP_DIR = REPOSITORY_ROOT / "tests" / "phase1" / "canonical_dump"
DIVERGENCE_DIR = REPOSITORY_ROOT / "tests" / "phase1"


class ChaCha8:
    def __init__(self, seed):
        constants = b"expand 32-byte k"
        self.initial = [
            int.from_bytes(constants[index : index + 4], "little")
            for index in range(0, 16, 4)
        ] + [
            int.from_bytes(seed[index : index + 4], "little")
            for index in range(0, 32, 4)
        ] + [0, 0, 0, 0]
        self.counter = 0
        self.words = []
        self.offset = 0

    @staticmethod
    def _rotate_left(value, amount):
        return ((value << amount) | (value >> (32 - amount))) & 0xFFFFFFFF

    @classmethod
    def _quarter_round(cls, state, a, b, c, d):
        state[a] = (state[a] + state[b]) & 0xFFFFFFFF
        state[d] = cls._rotate_left(state[d] ^ state[a], 16)
        state[c] = (state[c] + state[d]) & 0xFFFFFFFF
        state[b] = cls._rotate_left(state[b] ^ state[c], 12)
        state[a] = (state[a] + state[b]) & 0xFFFFFFFF
        state[d] = cls._rotate_left(state[d] ^ state[a], 8)
        state[c] = (state[c] + state[d]) & 0xFFFFFFFF
        state[b] = cls._rotate_left(state[b] ^ state[c], 7)

    def _next_block(self):
        initial = self.initial.copy()
        initial[12] = self.counter & 0xFFFFFFFF
        initial[13] = (self.counter >> 32) & 0xFFFFFFFF
        state = initial.copy()
        for _ in range(4):
            self._quarter_round(state, 0, 4, 8, 12)
            self._quarter_round(state, 1, 5, 9, 13)
            self._quarter_round(state, 2, 6, 10, 14)
            self._quarter_round(state, 3, 7, 11, 15)
            self._quarter_round(state, 0, 5, 10, 15)
            self._quarter_round(state, 1, 6, 11, 12)
            self._quarter_round(state, 2, 7, 8, 13)
            self._quarter_round(state, 3, 4, 9, 14)
        self.words = [
            (state[index] + initial[index]) & 0xFFFFFFFF
            for index in range(16)
        ]
        self.offset = 0
        self.counter += 1

    def read(self, length):
        output = bytearray()
        while len(output) < length:
            if self.offset == len(self.words):
                self._next_block()
            output.extend(self.words[self.offset].to_bytes(4, "little"))
            self.offset += 1
        return bytes(output[:length])


def _optional_state(code):
    return OPTIONAL_VALUES[code]


def _indexed_optional_value(code, index):
    value = _optional_state(code)
    if value is None or value == "":
        return value
    return f"{value}-{index}"


def _build_variant(index, rng):
    random_bytes = rng.read(128)
    presence = index % 8
    optional_code = (index // 8) % 27
    optional_states = (
        optional_code % 3,
        (optional_code // 3) % 3,
        (optional_code // 9) % 3,
    )
    byte_length = BYTE_LENGTHS[index % len(BYTE_LENGTHS)]
    duration = I64_EDGES[(index // len(I64_EDGES)) % len(I64_EDGES)]
    attenuation_count = ATTENUATION_COUNTS[(index // 216) % len(ATTENUATION_COUNTS)]

    call = UltronToolCall()
    call.timestamp_ns = I64_EDGES[index % len(I64_EDGES)]
    call.nonce = random_bytes[:byte_length]
    call.schema_version = f"ultron.v1/{index}"

    if presence & 1:
        intent = Intent(
            tool_name=f"tool-{index}",
            resource_uri=f"internal://resource/{index}",
            arguments_hash=random_bytes[16 : 16 + byte_length],
            provenance=index % 6,
        )
        rationale = _optional_state(optional_states[0])
        if rationale is not None:
            intent.rationale = rationale
        dag_node_id = _indexed_optional_value(optional_states[1], index)
        if dag_node_id is not None:
            intent.dag_node_id = dag_node_id
        parent_intent_id = _indexed_optional_value(optional_states[2], index)
        if parent_intent_id is not None:
            intent.parent_intent_id = parent_intent_id
        call.intent.CopyFrom(intent)

    if presence & 2:
        proof = CapabilityProof(
            issuer_public_key=random_bytes[32 : 32 + byte_length],
            signature=random_bytes[48 : 48 + byte_length],
            policy_hash=random_bytes[64 : 64 + byte_length],
        )
        for offset in range(attenuation_count):
            start = 80 + offset * 16
            proof.attenuation.append(random_bytes[start : start + byte_length])
        call.proof.CopyFrom(proof)

    if presence & 4:
        call.effect.CopyFrom(
            EffectCommitment(
                pre_state_hash=random_bytes[16 : 16 + byte_length],
                post_state_hash=random_bytes[32 : 32 + byte_length],
                syscall_class=index % 6,
                effectuation_tier=f"T{index % 5}",
                estimated_duration_ns=duration,
            )
        )
    return call


def _assert_optional_presence_distinct(field):
    encodings = []
    for value in OPTIONAL_VALUES:
        intent = Intent()
        if value is not None:
            setattr(intent, field, value)
        call = UltronToolCall(intent=intent)
        encodings.append(call.SerializeToString(deterministic=True))
    assert len(set(encodings)) == 3, f"{field} absent/empty/value encodings collapsed"


def _assert_variant_matrix(calls):
    assert len(calls) == VARIANT_COUNT
    presence = {
        (call.HasField("intent"), call.HasField("proof"), call.HasField("effect"))
        for call in calls
    }
    assert len(presence) == 8, f"message presence matrix incomplete: {presence}"

    intents = [call.intent for call in calls if call.HasField("intent")]
    for field in ("rationale", "dag_node_id", "parent_intent_id"):
        states = set()
        for intent in intents:
            if not intent.HasField(field):
                states.add(0)
            elif getattr(intent, field) == "":
                states.add(1)
            else:
                states.add(2)
        assert states == {0, 1, 2}, f"optional string matrix incomplete for {field}"

    attenuation_counts = {
        len(call.proof.attenuation)
        for call in calls
        if call.HasField("proof")
    }
    assert attenuation_counts == {0, 1, 3}
    for edge in I64_EDGES:
        assert any(call.timestamp_ns == edge for call in calls)
        assert any(
            call.HasField("effect") and call.effect.estimated_duration_ns == edge
            for call in calls
        )
    assert {len(call.nonce) for call in calls} == set(BYTE_LENGTHS)


def _write_divergence(index, rust_bytes, python_bytes):
    report = DIVERGENCE_DIR / f"canonical_divergence_{index}.txt"
    report.write_text(
        "\n".join(
            [
                f"variant={index}",
                f"rust_sha256={hashlib.sha256(rust_bytes).hexdigest()}",
                f"python_sha256={hashlib.sha256(python_bytes).hexdigest()}",
                f"rust={rust_bytes.hex()}",
                f"python={python_bytes.hex()}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return report


def test_canonical_parity_matches_1000_rust_variants():
    for field in ("rationale", "dag_node_id", "parent_intent_id"):
        _assert_optional_presence_distinct(field)

    rng = ChaCha8(bytes([0x42]) * 32)
    calls = [_build_variant(index, rng) for index in range(VARIANT_COUNT)]
    _assert_variant_matrix(calls)

    for index, call in enumerate(calls):
        rust_path = DUMP_DIR / f"{index}.bin"
        assert rust_path.is_file(), f"missing Rust dump {rust_path}"
        rust_bytes = rust_path.read_bytes()
        python_bytes = call.SerializeToString(deterministic=True)
        rust_hash = hashlib.sha256(rust_bytes).digest()
        python_hash = hashlib.sha256(python_bytes).digest()
        if rust_hash != python_hash or rust_bytes != python_bytes:
            report = _write_divergence(index, rust_bytes, python_bytes)
            raise AssertionError(f"variant {index} differs; evidence written to {report}")
