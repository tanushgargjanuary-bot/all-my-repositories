#!/usr/bin/env python3
"""Driver for the six Phase 2 gates. Two are stubbable and run; four are genuinely NOT RUN.

Per run-10 constraint 11 the four are recorded as NOT RUN with a reason. They are not stubbed
and they are not called PASS.
"""
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
GATES = os.path.join(HERE, "gates", "phase2")

EXECUTABLE = ["gate_p2_3_remote_content_send_denied", "gate_p2_6_a11y_kill_isolated"]

CDP_REASON = "requires real CDP / Gamescope / accessibility tree"
NOT_RUN = [
    {"gate": "P2-1", "name": "ui.launch(slack) in Gamescope, host cursor never moves",
     "result": "NOT RUN", "reason": CDP_REASON},
    {"gate": "P2-2", "name": "ui.read(slack, channel=#alice, limit=3) -> 3 remote-content msgs",
     "result": "NOT RUN", "reason": CDP_REASON},
    {"gate": "P2-4", "name": "two concurrent ui.launch in two Gamescopes, no shared cursor",
     "result": "NOT RUN", "reason": CDP_REASON},
    {"gate": "P2-5", "name": "CDP Runtime.evaluate reads a variable by name, no screenshot",
     "result": "NOT RUN", "reason": CDP_REASON},
]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    results = []
    for name in EXECUTABLE:
        t0 = time.monotonic()
        try:
            r = load(os.path.join(GATES, name + ".py"), name).run()
        except Exception as e:
            r = {"gate": name, "name": name, "result": "FAIL",
                 "detail": f"EXCEPTION {type(e).__name__}: {e}"}
        r["wall_s"] = round(time.monotonic() - t0, 2)
        results.append(r)
        print(f"  {r.get('gate','?'):6} {r['result']:5} {r.get('wall_s'):>7}s  "
              f"{r['name'][:52]}")
    for r in NOT_RUN:
        results.append(dict(r))
        print(f"  {r['gate']:6} NOT RUN          {r['name'][:52]}")

    results.sort(key=lambda r: r["gate"])
    n_pass = sum(1 for r in results if r["result"] == "PASS")
    n_fail = sum(1 for r in results if r["result"] == "FAIL")
    n_notrun = sum(1 for r in results if r["result"] == "NOT RUN")
    out = {
        "run": "run 10 — ULTRON Reference Oracle Extender",
        "phase": 2,
        "gates_total": 6,
        "executed": n_pass + n_fail, "pass": n_pass, "fail": n_fail, "not_run": n_notrun,
        "not_run_reason": CDP_REASON,
        "contradictions": [r["gate"] for r in results if r.get("blueprint_contradiction")],
        "results": results,
    }
    dest = os.path.join(HERE, "GATE_RESULTS_P2.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\n{n_pass} PASS / {n_fail} FAIL / {n_notrun} NOT RUN (of 6)")
    print("wrote " + dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
