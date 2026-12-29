#!/usr/bin/env python3
"""P10 — run every Phase 1 gate that can run here, print a table, exit non-zero on any FAIL.

NOT RUN is not a failure; a gate that cannot exercise real logic is reported and left alone.
"""
import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
GATES = os.path.join(HERE, "gates")
sys.path.insert(0, HERE)


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(GATES, name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ORDER = ["gate_01_spine.py", "gate_02_sqlite.py", "gate_03_restart.py",
         "gate_04_provenance.py", "gate_05_nonce.py", "gate_06_effect_hash.py",
         "gate_07_reaper.py", "gate_08_landlock.py", "gate_09_heartbeat.py",
         "gate_10_canonical.py", "gate_15_crypto_shred.py"]


def main():
    rows, failed = [], 0
    for f in ORDER:
        try:
            mod = load(f)
            r = mod.run()
        except Exception:
            r = {"gate": f.split("_")[1], "name": f, "result": "ERROR",
                 "detail": traceback.format_exc().splitlines()[-1]}
            failed += 1
        rows.append(r)
        if r["result"] == "FAIL":
            failed += 1
        print(f"gate {r['gate']:>2}  {r['result']:<7}  {r['name']}")
        print(f"           {r['detail']}")

    counts = {}
    for r in rows:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    print("\nsummary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    out = os.path.join(HERE, "GATE_RESULTS.json")
    with open(out, "w") as fh:
        json.dump(rows, fh, indent=2)
    print("written:", out)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
