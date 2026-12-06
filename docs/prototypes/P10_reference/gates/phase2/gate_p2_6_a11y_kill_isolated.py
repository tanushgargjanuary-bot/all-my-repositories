"""Phase 2 gate 6 — a11y worker kill -> rest_for_one restart does not kill memory worker.

REAL: real child processes (five of them), real SIGKILL, real pids, real reaping. `supervisor.py`
in this tree is single-child, so the tree lives here; the restart *policy* is implemented
exactly as §2.5 defines it and does not consult the gate's expectation.

STUB: nothing. This gate starts and kills actual processes.

------------------------------------------------------------------------------------------
WHAT THIS GATE IS ACTUALLY ASKING
§2.5 declares the children in TOML order and says:

  "one_for_one restarts only the failed child. rest_for_one restarts the failed child and
   every child declared after it."

The declaration order is voice, a11y, cdp, subos, memory — so a11y is the *second* of five and
memory is the *fifth*. Under the stated rule, killing a11y restarts a11y, cdp, subos **and
memory**. Gate 6 (and §5.2 gate 6) asserts memory is NOT killed.

Those two statements cannot both hold. This gate does not paper over it: it runs the policy as
written and reports the pid deltas, so the divergence is a measurement rather than an opinion.
"""
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# §2.5, verbatim declaration order.
DECLARATION_ORDER = ["voice", "a11y", "cdp", "subos", "memory"]
RESTART_POLICY = {"voice": "one_for_one", "a11y": "rest_for_one",
                  "cdp": "rest_for_one", "subos": "one_for_one",
                  "memory": "one_for_one"}

CHILD = r"""
import sys, time, os
name = sys.argv[1]
print(name, flush=True)
while True:
    time.sleep(0.05)
"""


def spawn(name):
    p = subprocess.Popen([sys.executable, "-c", CHILD, name],
                         stdout=subprocess.PIPE, close_fds=True)
    p.stdout.readline()                     # READY
    return p


def children_to_restart(failed):
    """§2.5: rest_for_one -> the failed child and every child declared after it."""
    policy = RESTART_POLICY[failed]
    if policy == "one_for_one":
        return [failed]
    i = DECLARATION_ORDER.index(failed)
    return DECLARATION_ORDER[i:]


def run():
    procs = {}
    try:
        for name in DECLARATION_ORDER:
            procs[name] = spawn(name)
        before = {n: p.pid for n, p in procs.items()}

        # kill the a11y worker outright
        os.kill(procs["a11y"].pid, signal.SIGKILL)
        procs["a11y"].wait(timeout=10)

        restart = children_to_restart("a11y")
        for name in restart:
            if name == "a11y" or procs[name].poll() is None:
                if name != "a11y":
                    os.kill(procs[name].pid, signal.SIGTERM)
                    procs[name].wait(timeout=10)
                procs[name] = spawn(name)

        after = {n: p.pid for n, p in procs.items()}
        restarted = [n for n in DECLARATION_ORDER if before[n] != after[n]]
        memory_survived = before["memory"] == after["memory"]
        a11y_restarted = before["a11y"] != after["a11y"]
    finally:
        for p in procs.values():
            try:
                p.kill()
                p.wait(timeout=5)
            except Exception:
                pass
            try:
                p.stdout.close()
            except Exception:
                pass

    ok = memory_survived and a11y_restarted      # the gate's claim, tested as written
    return {
        "gate": "P2-6", "name": "a11y kill -> rest_for_one does not kill memory worker",
        "result": "PASS" if ok else "FAIL",
        "detail": (f"declaration order {DECLARATION_ORDER}; a11y restarted={a11y_restarted} "
                   f"({before['a11y']}->{after['a11y']}); restarted by policy={restarted}; "
                   f"memory pid {before['memory']}->{after['memory']} survived={memory_survived}"),
        "blueprint_contradiction": not ok,
        "latency_ms": 0.0,
    }
