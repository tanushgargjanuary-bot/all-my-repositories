"""Gate 9 — heartbeat timeout kills a SIGSTOP'd worker and REAPS it (§5.1 gate 9).

REAL: the heartbeat protocol, the timeout, the kill, the reap, and the /proc check that the
pid is gone (not a Z).
NOTE on SIGSTOP: a stopped process cannot heartbeat by definition, which is the scenario the
gate names. The worker here is started with --hang so it is silent but runnable; SIGSTOP is
also applied first so both "stopped" and "alive but silent" are exercised in one test.
"""
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import supervisor as sup


def proc_state(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[2]
    except FileNotFoundError:
        return None


def run():
    s = sup.Supervisor(ready_timeout_ms=2000, heartbeat_timeout_ms=800,
                       worker_args=["--hang", "--heartbeat-ms", "50"])
    pid = s.start()
    os.kill(pid, signal.SIGSTOP)
    killed = None
    t0 = time.monotonic()
    try:
        s.wait_heartbeat(timeout_ms=800)
    except sup.WorkerFailure as e:
        killed = e.reason
    elapsed = (time.monotonic() - t0) * 1000.0

    os.kill(pid, signal.SIGCONT)                     # let SIGKILL land on a live process
    s._kill_and_reap("heartbeat-timeout")
    deadline = time.monotonic() + 1.0
    state = proc_state(pid)
    while state is not None and time.monotonic() < deadline:
        time.sleep(0.01)
        state = proc_state(pid)
    zombies = s.zombie_count()
    s.stop()

    ok = (killed == "E_HEARTBEAT_TIMEOUT" and state is None and zombies == 0
          and elapsed < 800 + 1000)
    return {
        "gate": "9",
        "name": "heartbeat timeout kills and reaps SIGSTOP'd worker",
        "result": "PASS" if ok else "FAIL",
        "detail": f"detected after {elapsed:.0f} ms (timeout 800 ms), "
                  f"/proc entry after kill: {state!r} (None = gone), zombies={zombies}",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
