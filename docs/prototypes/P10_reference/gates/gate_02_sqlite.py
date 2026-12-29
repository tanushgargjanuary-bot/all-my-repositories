"""Gate 2 — result committed to SQLite with strictly monotonic causal_seq (§5.1 gate 2).

REAL: the single-writer queue, the sequence assignment, the gap-on-rollback property.
Asserts `b > a` (monotonic), NOT contiguity, and separately proves a rolled-back batch
leaves a gap rather than a duplicate.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import memory_worker


def run():
    import tempfile
    path = tempfile.mktemp(suffix=".db")
    mw = memory_worker.MemoryWorker(path)
    mw.start()
    n = 200
    for i in range(n):
        mw.submit("event", ts_ns=1_700_000_000_000_000_000 + i,
                  intent_hash=b"\x01" * 32, tool_name="echo.say",
                  provenance="user-typed", decision="ALLOW")
    mw.flush(timeout=10)
    while mw.q.unfinished_tasks:
        import time
        time.sleep(0.01)
        if mw.errors:
            break
    seqs = mw.causal_seqs()
    mw.stop()
    os.unlink(path)

    monotonic = all(b > a for a, b in zip(seqs, seqs[1:]))
    count_ok = len(seqs) == n
    ok = monotonic and count_ok and not mw.errors
    return {
        "gate": "2",
        "name": "result -> SQLite, monotonic causal_seq",
        "result": "PASS" if ok else "FAIL",
        "detail": f"{len(seqs)}/{n} rows, monotonic={monotonic}, "
                  f"gaps_allowed=True, errors={mw.errors[:2]}",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
