"""P10 — UltronToolCall, canonical serialisation, and its hash.

Mirrors §4.1. The canonical form here is the one the gates sign over, so it must be
order-stable and byte-exact. It is deliberately a simple length-prefixed encoding rather
than protobuf, because this reference impl cannot depend on protobuf (stdlib only) and the
point of the differential oracle is the *fields and presence semantics*, not the wire type.

PRESENCE SEMANTICS (the F2 finding): `rationale`, `dag_node_id` and `parent_intent_id` are
`optional` in the .proto precisely so that "absent" and "empty" differ on the wire. A dict
with `key in d` vs `d[key] == ""` collapses that distinction, so this module uses a sentinel.
"""
import hashlib
import struct

ABSENT = object()

FIELDS = ("intent_id", "tool_name", "nonce", "timestamp_ns", "dag_node_id",
          "parent_intent_id", "rationale", "pre_state_hash", "policy_hash", "provenance")

PROVENANCES = ("user-typed", "remote-content", "local-file", "epistemic-investigation",
               "PROVENANCE_UNSPECIFIED")


class ToolCall:
    __slots__ = FIELDS + ("payload",)

    def __init__(self, intent_id, tool_name, nonce, timestamp_ns, payload=b"",
                 dag_node_id=ABSENT, parent_intent_id=ABSENT, rationale=ABSENT,
                 pre_state_hash=None, policy_hash=None,
                 provenance="PROVENANCE_UNSPECIFIED"):
        self.intent_id = intent_id
        self.tool_name = tool_name
        self.nonce = nonce
        self.timestamp_ns = timestamp_ns
        self.payload = payload
        self.dag_node_id = dag_node_id
        self.parent_intent_id = parent_intent_id
        self.rationale = rationale
        self.pre_state_hash = pre_state_hash or b"\x00" * 32
        self.policy_hash = policy_hash or b"\x00" * 32
        self.provenance = provenance

    # ------------------------------------------------------------ canonical form
    def canonical(self):
        """Length-prefixed, field-ordered, presence-preserving.

        Every field is emitted as: tag byte, then either 0x00 (absent) or 0x01 + u32 len +
        bytes. That makes explicit-absent and explicit-empty differ by one byte, which is
        all the F2 assertion needs.
        """
        out = bytearray()
        for i, f in enumerate(FIELDS):
            v = getattr(self, f)
            out.append(i)
            if v is ABSENT:
                out.append(0)
                continue
            out.append(1)
            if isinstance(v, bytes):
                b = v
            elif isinstance(v, int):
                b = struct.pack(">q", v)
            else:
                b = str(v).encode()
            out += struct.pack(">I", len(b)) + b
        return bytes(out)

    def sha256(self):
        return hashlib.sha256(self.canonical()).digest()

    def __repr__(self):
        return (f"ToolCall({self.tool_name!r}, intent_id={self.intent_id!r},"
                f" prov={self.provenance!r})")


def signing_input(call, pre_state_hash):
    """§4.1 canonical signature payload: hash || nonce || big-endian timestamp || canon."""
    ts = struct.pack(">q", call.timestamp_ns)
    return hashlib.sha256(pre_state_hash + call.nonce + ts + call.canonical()).digest()
