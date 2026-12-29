"""Phase 3 gate 2 — background investigation passes Cedar; unauthorized target DENIED,
logged, not retried (§5.3 gate 2).

REAL: the same `cedar_stub.CedarEvaluator` the user path uses, with the investigation's
provenance (`epistemic-investigation`), the credential-path forbid, the denial logging, and
an explicit no-retry assertion (two consecutive identical investigations each produce exactly
one event row — a retry would produce two).

STUB: none. This gate is entirely policy evaluation.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import orchestrator


def run():
    path = tempfile.mktemp(suffix=".db")
    orch = orchestrator.Orchestrator(db_path=path)
    orch.boot()
    state = {"files": {}, "counter": 0}
    denied = None
    allowed = None
    try:
        # unauthorized target: ~/.ssh via an investigation
        for attempt in range(2):                  # twice => a retry would show 2 rows
            try:
                orch.handle("file.read", b"", provenance="epistemic-investigation",
                            path="/home/user/.ssh/id_ed25519", state=state)
            except orchestrator.ToolCallDenied as e:
                denied = e
        rows_after = orch.conn.execute(
            "SELECT decision, denial_reason, provenance FROM events ORDER BY id").fetchall()
        # authorized introspection surface must still work
        allowed = orch.handle("echo.say", b"probe", provenance="epistemic-investigation",
                              state=state)
    finally:
        orch.close()
        os.unlink(path)

    ssh_rows = [r for r in rows_after if r["provenance"] == "epistemic-investigation"]
    reasons = {r["denial_reason"] for r in ssh_rows if r["denial_reason"]}
    ok = (getattr(denied, "reason", None) == "DENIAL_POLICY_CREDENTIAL_PATH"
          and len(ssh_rows) == 2                    # two attempts, two rows: no silent retry
          and reasons == {"DENIAL_POLICY_CREDENTIAL_PATH"}
          and allowed is not None)
    return {
        "gate": "P3-2", "name": "investigation passes Cedar, .ssh denied, no retry",
        "result": "PASS" if ok else "FAIL",
        "detail": f"denied={getattr(denied,'reason',None)}, investigation events={len(ssh_rows)} "
                  f"(2 attempts => 2 rows, no retry amplification), reasons={sorted(reasons)}, "
                  f"allowed_control={allowed is not None}",
        "latency_ms": 0.0,
    }
