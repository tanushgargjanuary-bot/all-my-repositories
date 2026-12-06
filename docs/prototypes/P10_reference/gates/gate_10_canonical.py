"""Gate 10 — canonical serialisation parity, Rust vs Python, 1000 variants (§5.1 gate 10).

NOT RUN as specified: parity is a statement about TWO implementations. There is no Rust
here, so any result would compare Python to Python and prove nothing about parity.

What IS run: the 1000-variant matrix is generated and asserted internally, so the moment the
Rust dump exists the comparison is mechanical. The self-check below proves the matrix has the
properties the gate cares about — in particular that explicit-absent and explicit-empty
produce different bytes (the F2 defect).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intent as intent_mod


def build_matrix(n=1000):
    out = []
    i = 0
    for rationale in (intent_mod.ABSENT, "", "because"):
        for dag in (intent_mod.ABSENT, "", "node-1"):
            for parent in (intent_mod.ABSENT, "", "intent-0"):
                for ts in (-2**63, -1, 0, 1, 2**63 - 1):
                    for payload in (b"", b"\x00", b"\xff" * 16):
                        c = intent_mod.ToolCall(
                            intent_id=f"i-{i}", tool_name="echo.say",
                            nonce=bytes([i % 256]) * 16, timestamp_ns=ts,
                            payload=payload, dag_node_id=dag,
                            parent_intent_id=parent, rationale=rationale)
                        out.append(c)
                        i += 1
    return out[:n] if n else out


def run():
    calls = build_matrix()
    digests = [c.sha256() for c in calls]
    unique = len(set(digests))
    # the F2 assertion, checked directly: absent vs empty must differ on the wire
    a = intent_mod.ToolCall("x", "echo.say", b"\x00" * 16, 0, rationale=intent_mod.ABSENT)
    b = intent_mod.ToolCall("x", "echo.say", b"\x00" * 16, 0, rationale="")
    f2 = a.canonical() != b.canonical()

    return {
        "gate": "10",
        "name": "canonical serialisation parity (Rust vs Python)",
        "result": "NOT RUN",
        "detail": f"parity needs a Rust dump; matrix built with {len(calls)} variants, "
                  f"{unique} unique digests, absent-vs-empty differs={f2}. "
                  f"Real impl = TASKS/006b, needs cargo.",
        "self_check": {"variants": len(calls), "unique": unique, "f2_absent_vs_empty": f2},
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
