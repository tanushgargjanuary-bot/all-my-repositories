"""Gate 7 — orchestrator survives 100 consecutive SIGKILLs of the echo worker with no
fd/zombie leak (§5.1 gate 7).

REAL: 100 real SIGKILLs, 100 real restarts, /proc-based zombie and fd counting.
The fd count is read from /proc/<pid>/fd, not from the supervisor's own bookkeeping, so a
leak in the supervisor's accounting cannot mask a real leak.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import supervisor as sup


def fd_count():
    return len(os.listdir(f"/proc/{os.getpid()}/fd"))


def run(kills=100):
    s = sup.Supervisor(ready_timeout_ms=2000, max_restarts=1000)
    s.start()
    baseline = fd_count()
    zombies_seen = 0
    for i in range(kills):
        pid = s.proc.pid
        os.kill(pid, 9)
        s._reap()                                    # the supervisor's own reap path
        zombies_seen = max(zombies_seen, s.zombie_count())
        s.restart_after_failure()
    after = fd_count()
    zombies_end = s.zombie_count()
    s.stop()
    ok = zombies_end == 0 and zombies_seen == 0 and (after - baseline) <= 2
    return {
        "gate": "7",
        "name": "100 SIGKILLs, no fd/zombie leak",
        "result": "PASS" if ok else "FAIL",
        "detail": f"{kills} kills+restarts, fd {baseline} -> {after} "
                  f"(delta {after - baseline}, <=2 allowed), "
                  f"zombies seen {zombies_seen}, at end {zombies_end}",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
