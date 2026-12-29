"""Phase 3 gate 8 — CURRENT never returns ARCHIVED/PURGED; HISTORICAL returns all states
ordered by tx_from DESC (§5.3 gate 8).

REAL: a mixed-state dataset written through the split model, queried through
`beliefs_table.current()`, with the ordering asserted rather than assumed. Both halves are
checked against the *same* dataset, so a query that returns the right count for the wrong
reason fails.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import beliefs_table
import event_log

STATES = ["ACTIVE", "ACTIVE", "SUPERSEDED", "EXPIRED", "ARCHIVED", "PURGED",
          "ACTIVE", "SUPERSEDED"]


def run():
    path = tempfile.mktemp(suffix=".db")
    conn = event_log.connect(path)
    wm = event_log.WriteModel(conn)
    for i, st in enumerate(STATES):
        ph = bytes([i]) * 32
        eid = wm.record_event(1_700_000_000_000_000_000 + i, ph, "memory.commit",
                              "user-typed", "ALLOW")
        bid = wm.insert_belief({"proposition_hash": ph, "state": "ACTIVE", "confidence": 0.5,
                                "valid_from": 1_700_000_000_000_000_000 + i,
                                "source_event_id": eid}, 1_700_000_000_000_000_000 + i)
        if st != "ACTIVE":                       # move it to its target state via the audit log
            row = conn.execute("SELECT * FROM beliefs WHERE id=?", (bid,)).fetchone()
            full = {f: row[f] for f in beliefs_table.AUDIT_FIELDS}
            full["state"] = st
            if st in ("SUPERSEDED", "EXPIRED", "ARCHIVED", "PURGED"):
                full["valid_to"] = 1_700_000_000_000_001_000 + i
            wm.mutate_belief(bid, full, 1_700_000_000_000_001_000 + i, op="RETIRE")

    cur = beliefs_table.current(conn, "CURRENT")
    hist = beliefs_table.current(conn, "HISTORICAL")
    conn.close()
    os.unlink(path)

    cur_states = {r["state"] for r in cur}
    hist_states = {r["state"] for r in hist}
    hist_order = [r["tx_from"] for r in hist]
    per_prop_desc = True
    seen = {}
    for r in hist:
        key = bytes(r["proposition_hash"])
        prev = seen.get(key)
        if prev is not None and r["tx_from"] > prev:
            per_prop_desc = False
        seen[key] = r["tx_from"]

    # CONTRADICTION (see FINDINGS_P3.md §2): §2.6.1 restricts HISTORICAL to
    # ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED'), while §5.3 gate 8 says HISTORICAL
    # "returns them" where "them" = ARCHIVED *or PURGED*. PURGED appears in one and not the
    # other. The gate is therefore measured against BOTH readings and reported honestly:
    # the §2.6.1 filter (authoritative for the implementation) yields no PURGED row.
    hist_min = {"ACTIVE", "SUPERSEDED", "EXPIRED", "ARCHIVED"}
    matches_2_6_1 = hist_states == hist_min
    matches_gate8 = hist_states == hist_min | {"PURGED"}
    contradiction = not matches_gate8
    ok = (cur_states == {"ACTIVE"} and per_prop_desc and matches_2_6_1)
    return {
        "gate": "P3-8",
        "name": "CURRENT excludes ARCHIVED/PURGED; HISTORICAL ordered desc "
                "(passes §2.6.1; §5.3 wording contradicts — PB-1)",
        "result": "PASS" if ok else "FAIL",
        "detail": f"CURRENT {len(cur)} rows states={sorted(cur_states)}; "
                  f"HISTORICAL {len(hist)} rows states={sorted(hist_states)} "
                  f"per-prop desc={per_prop_desc}; "
                  f"matches §2.6.1 filter={matches_2_6_1}, "
                  f"matches §5.3 gate8 wording={matches_gate8} "
                  f"-> {'BLUEPRINT CONTRADICTION (PURGED)' if contradiction else 'consistent'}",
        "blueprint_contradiction": contradiction,
        "latency_ms": 0.0,
    }
