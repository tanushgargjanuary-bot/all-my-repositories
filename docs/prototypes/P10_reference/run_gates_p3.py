#!/usr/bin/env python3
"""Driver for the eight Phase 3 gates. Writes GATE_RESULTS_P3.json."""
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
GATES = os.path.join(HERE, "gates", "phase3")

ORDER = [
    "gate_p3_1_surprise_spawn",
    "gate_p3_2_investigation_passes_cedar",
    "gate_p3_3_belief_at_1m",
    "gate_p3_4_depth5_traversal_1m",
    "gate_p3_5_purge_unrecoverable",
    "gate_p3_6_no_write_skew",
    "gate_p3_7_gamma_decay",
    "gate_p3_8_current_vs_historical",
]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    results = []
    for name in ORDER:
        path = os.path.join(GATES, name + ".py")
        t0 = time.monotonic()
        try:
            r = load(path, name).run()
        except Exception as e:                       # a crash is a FAIL, never a skip
            r = {"gate": name, "name": name, "result": "FAIL",
                 "detail": f"EXCEPTION {type(e).__name__}: {e}", "latency_ms": 0.0}
        r["wall_s"] = round(time.monotonic() - t0, 2)
        results.append(r)
        print(f"  {r.get('gate','?'):6} {r['result']:5} {r.get('wall_s'):>7}s  "
              f"{r['name'][:52]}")

    n_pass = sum(1 for r in results if r["result"] == "PASS")
    n_fail = sum(1 for r in results if r["result"] == "FAIL")
    n_notrun = sum(1 for r in results if r["result"] == "NOT RUN")
    threshold_met = n_pass >= 6

    out = {
        "run": "run 10 — ULTRON Reference Oracle Extender",
        "phase": 3,
        "executed": len(results),
        "pass": n_pass, "fail": n_fail, "not_run": n_notrun,
        "pass_threshold": ">= 6 of 8",
        "threshold_met": threshold_met,
        "contradictions": [r["gate"] for r in results if r.get("blueprint_contradiction")],
        "results": results,
    }
    dest = os.path.join(HERE, "GATE_RESULTS_P3.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\n{n_pass} PASS / {n_fail} FAIL / {n_notrun} NOT RUN "
          f"-> threshold >=6 {'MET' if threshold_met else 'NOT MET'}")
    if out["contradictions"]:
        print("blueprint contradictions: " + ", ".join(out["contradictions"]))
    print("wrote " + dest)
    return 0 if threshold_met else 1


if __name__ == "__main__":
    sys.exit(main())
