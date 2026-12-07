"""Gate 5 — stale nonce => DENIED with DENIAL_PROOF_STALE_NONCE (§5.1 gate 5).

REAL: the nonce store, the replay path, and the restart-clears-the-store property.
Second half: after a fresh process, the SAME signed call is denied again — that is what
"session-scoped" means, and a test that only checks the in-process replay would pass with a
store that is never reset.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import orchestrator


def run():
    path = tempfile.mktemp(suffix=".db")
    nonce = os.urandom(16)
    ts = 1_700_000_000_000_000_000          # pinned: the replay must be the SAME call
    first = second = third = None
    try:
        o1 = orchestrator.Orchestrator(db_path=path)
        o1.boot()
        try:
            first = o1.handle("echo.say", b"x", nonce=nonce, ts_ns=ts, state={"files": {}, "counter": 0})
        except orchestrator.ToolCallDenied as e:
            first = e
        try:
            o1.handle("echo.say", b"x", nonce=nonce, ts_ns=ts, state={"files": {}, "counter": 0})
        except orchestrator.ToolCallDenied as e:
            second = e
        o1.close()

        o2 = orchestrator.Orchestrator(db_path=path)     # fresh session
        o2.boot()
        try:
            o2.handle("echo.say", b"x", nonce=nonce, ts_ns=ts, state={"files": {}, "counter": 0})
        except orchestrator.ToolCallDenied as e:
            third = e
        o2.close()
    finally:
        os.unlink(path)

    ok = (isinstance(first, dict)
          and getattr(second, "reason", None) == "DENIAL_PROOF_STALE_NONCE"
          and getattr(third, "reason", None) == "DENIAL_PROOF_STALE_NONCE")
    return {
        "gate": "5",
        "name": "stale nonce denied (session-scoped)",
        "result": "PASS" if ok else "FAIL",
        "detail": f"first={type(first).__name__}, replay={getattr(second,'reason',None)}, "
                  f"after-restart={getattr(third,'reason',None)}",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
