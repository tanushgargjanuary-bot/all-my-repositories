"""Phase 3 gate 1 — contradicted belief -> surprise > 2.5 -> DAG node spawned within 100 ms.

REAL: the §3.7 surprise computation (Beta posterior, -log predictive likelihood), the
threshold comparison, BALD over a 5-draw posterior ensemble, argmax query selection, and the
wall-clock from contradiction to the spawned node.

STUB: the observation model. `observation` arrives as a bool because a real one comes from
the LLM harness. That is the external dependency, not the calculation: surprise and BALD are
computed from the posterior, and beta_math.selfcheck() pins them to hand-computed values.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import beta_math
import dag_planner

QUERIES = [("shell.history", "internal://shell"), ("env.read", "internal://env"),
           ("config.read", "internal://config"), ("tasklist", "internal://proc"),
           ("file.read", "internal://dotfiles")]


def run():
    conf = 0.92                                  # contradicted => surprise 2.526 > 2.5
    t0 = time.monotonic()
    s = beta_math.surprise(conf, observation=False)
    spawned = None
    best = 0.0
    spawned_resource = None
    if s > beta_math.SURPRISE_THRESHOLD:
        import random
        scored = [((tool, uri),
                   beta_math.bald(conf, lambda theta: theta, random.Random(i)))
                  for i, (tool, uri) in enumerate(QUERIES)]
        (tool_star, uri_star), best = max(scored, key=lambda z: z[1])
        spawned = dag_planner.Node(f"investigate-{tool_star}", tool_star,
                                   fail_reason=None)
        spawned_resource = uri_star
    elapsed_ms = (time.monotonic() - t0) * 1000.0

    # control: an agreeing observation must NOT spawn
    s_ok = beta_math.surprise(conf, observation=True)
    no_spawn = not (s_ok > beta_math.SURPRISE_THRESHOLD)

    ok = (s > 2.5 and spawned is not None and elapsed_ms < 100.0 and no_spawn
          and best > 0.0)
    return {
        "gate": "P3-1", "name": "surprise spawns investigation",
        "result": "PASS" if ok else "FAIL",
        "detail": f"surprise={s:.4f} (>2.5), spawned={spawned.node_id if spawned else None}, "
                  f"resource={spawned_resource}, BALD={best:.4f}, "
                  f"latency={elapsed_ms:.2f} ms (<100), control_surprise={s_ok:.4f} "
                  f"no_spawn={no_spawn}",
        "latency_ms": round(elapsed_ms, 3),
    }
