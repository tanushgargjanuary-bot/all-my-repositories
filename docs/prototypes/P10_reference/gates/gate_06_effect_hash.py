"""Gate 6 — mismatched effect pre_state_hash => DENIED with
DENIAL_EFFECT_PRE_HASH_MISMATCH and no effect occurs (§5.1 gate 6).

REAL: the hash comparison before dispatch, and the absence of the side effect. The
deliberate mismatch is a genuine divergence between the commitment and the world, not a
mocked return value.
"""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import orchestrator


def run():
    path = tempfile.mktemp(suffix=".db")
    orch = orchestrator.Orchestrator(db_path=path)
    orch.boot()
    state = {"files": {}, "counter": 0}
    wrong = hashlib.sha256(b"not-the-real-state").digest()
    denied = None
    try:
        try:
            orch.handle("file.write", b"payload", provenance="user-typed",
                        path="/home/user/x.txt", state=state, pre_state_hash=wrong)
        except orchestrator.ToolCallDenied as e:
            denied = e
        rows = orch.conn.execute("SELECT denial_reason FROM events").fetchall()
    finally:
        orch.close()
        os.unlink(path)

    ok = (getattr(denied, "reason", None) == "DENIAL_EFFECT_PRE_HASH_MISMATCH"
          and "/home/user/x.txt" not in state["files"]
          and any(r["denial_reason"] == "DENIAL_EFFECT_PRE_HASH_MISMATCH" for r in rows))
    return {
        "gate": "6",
        "name": "effect pre_state_hash mismatch -> deny, no effect",
        "result": "PASS" if ok else "FAIL",
        "detail": f"denied={getattr(denied,'reason',None)}, "
                  f"file_written={'/home/user/x.txt' in state['files']} (must be False), "
                  f"recorded={len(rows)} row(s)",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
