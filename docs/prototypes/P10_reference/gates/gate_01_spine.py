"""Gate 1 — stdin text command -> echo.say Intent -> Cedar -> Ed25519 -> dispatch -> echo
-> result, end to end (§5.1 gate 1).

REAL: the whole spine, including a real forked worker and a real Cedar evaluation.
STUB: the signature (HMAC) and the transport (pipe). Neither is what this gate asserts, so
the gate is meaningful — but the latency number is a Python-pipe number and is reported
separately from the 50 ms budget, which belongs to the Rust implementation.

NOT RUN: the p99 <= 50 ms criterion. It is a statement about the Rust ring and cannot be
measured against a pipe. Gate verdict is PASS on correctness, and the timing column says
NOT RUN with that reason.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import orchestrator


def run(iterations=50):
    orch = orchestrator.Orchestrator(db_path=":memory:")
    orch.boot()
    lat = []
    try:
        for i in range(iterations):
            payload = f"hello-{i}".encode()
            t0 = time.monotonic()
            out = orch.handle("echo.say", payload)
            lat.append((time.monotonic() - t0) * 1000.0)
            assert out["result"] == b"echo:" + payload, \
                f"worker did not echo: {out['result']!r}"
    finally:
        orch.close()
    lat.sort()
    p50 = lat[len(lat) // 2]
    p99 = lat[int(len(lat) * 0.99) - 1]
    return {
        "gate": "1",
        "name": "stdin echo spine",
        "result": "PASS",
        "detail": f"{iterations}/{iterations} echoed through a real worker subprocess",
        "timing": "NOT RUN — p99<=50ms is a Rust ring criterion; "
                  f"python-pipe p50 {p50:.2f} ms p99 {p99:.2f} ms is NOT that number",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
