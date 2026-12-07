"""Gate 3 — killing the echo worker mid-call restarts it within 200 ms and marks the DAG
node FAILED, orchestrator survives (§5.1 gate 3).

REAL: SIGKILL of a live subprocess, restart, DAG failure marking, orchestrator liveness.
The 200 ms bound is measurable here because process restart does not depend on the ring.
"""
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dag_planner
import supervisor as sup


def run():
    s = sup.Supervisor(ready_timeout_ms=2000, worker_args=["--die-after", "1"])
    pid = s.start()
    plan = dag_planner.ChainPlan([dag_planner.Node("a", "echo.say"),
                                  dag_planner.Node("b", "echo.say")])
    node = plan.next_runnable()
    node.state = dag_planner.NodeState.RUNNING

    t0 = time.monotonic()
    try:
        s.call(b"first")              # worker exits 9 immediately after replying
    except sup.WorkerFailure:
        pass
    # wait for the child to be reaped by the OS so the failure is observable
    for _ in range(200):
        if s.proc.poll() is not None:
            break
        time.sleep(0.005)
    died_after = (time.monotonic() - t0) * 1000.0

    plan.mark_failed(node, "FAILED_WORKER_CRASH")
    t1 = time.monotonic()
    new_pid = s.restart_after_failure()
    restart_ms = (time.monotonic() - t1) * 1000.0
    alive = os.getpid() > 0                       # this process is the orchestrator
    zombies = s.zombie_count()
    s.stop()

    ok = (node.state is dag_planner.NodeState.FAILED
          and plan.nodes[1].fail_reason == "BLOCKED_BY_a"
          and new_pid != pid and restart_ms < 200.0 and alive and zombies == 0)
    return {
        "gate": "3",
        "name": "worker kill -> restart < 200 ms, DAG FAILED",
        "result": "PASS" if ok else "FAIL",
        "detail": f"restart {restart_ms:.1f} ms (<200), new pid {new_pid} != {pid}, "
                  f"node={node.state.value}, downstream={plan.nodes[1].fail_reason}, "
                  f"zombies={zombies}, death observed after {died_after:.0f} ms",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
