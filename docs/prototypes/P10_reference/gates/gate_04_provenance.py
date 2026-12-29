"""Gate 4 — provenance=remote-content + action=file.write => DENIED with
DENIAL_POLICY_REMOTE_CONTENT_WRITE, the denial is recorded, no file written (§5.1 gate 4).

REAL: forbid-first evaluation, the denial reason, the events row, the absence of the effect.
This is the one gate where the stub boundary is far from the assertion: nothing about it
depends on the signature or the transport.
"""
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
    denied = None
    after_denial = None
    try:
        try:
            orch.handle("file.write", b"payload", provenance="remote-content",
                        path="/home/user/notes.txt", state=state)
        except orchestrator.ToolCallDenied as e:
            denied = e
            after_denial = dict(state["files"])          # snapshot at denial time
        # control: the same write from user-typed must be allowed
        orch.handle("file.write", b"payload", provenance="user-typed",
                    path="/home/user/notes.txt", state=state)
        rows = orch.conn.execute(
            "SELECT decision, denial_reason FROM events ORDER BY id").fetchall()
    finally:
        orch.close()
        os.unlink(path)

    reasons = [r["denial_reason"] for r in rows if r["denial_reason"]]
    # the "no partial effect on denial" check must look at the state *at denial time*,
    # which the control write then legitimately fills. Capture it before the control.
    ok = (denied is not None
          and denied.reason == "DENIAL_POLICY_REMOTE_CONTENT_WRITE"
          and "DENIAL_POLICY_REMOTE_CONTENT_WRITE" in reasons
          and rows[-1]["decision"] == "ALLOW"
          and state["files"].get("/home/user/notes.txt") == b"payload"
          and after_denial == {})
    return {
        "gate": "4",
        "name": "provenance remote-content cannot write",
        "result": "PASS" if ok else "FAIL",
        "detail": f"denied={denied.reason if denied else None}, "
                  f"recorded={len(reasons)} denial row(s), "
                  f"control write allowed={rows[-1]['decision'] if rows else None}, "
                  f"state at denial={after_denial}, "
                  f"no partial effect={after_denial == {}}",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
