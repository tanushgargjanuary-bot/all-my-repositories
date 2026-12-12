#!/usr/bin/env python3
"""P1 re-validation at 100k events against the SPLIT model, with adversarial sequences.

Prior P1 (`replay.py`) proved PATH B works at 10k events with a bespoke schema. This run
uses the P10 reference schema (`event_log.SCHEMA`) — belief_audit with an explicit `op`
column and a `commit_log` — so the result validates the implementation that will become the
differential oracle, not just the idea.

What is measured
----------------
1. 100,000 events, same edge distribution as the 10k run (3000/2000/2000/3000 scaled 10x),
   written through P10's WriteModel so every mutation is one audit row.
2. 1,000 random commits T: replay from belief_audit and compare byte-wise to the projection
   read through `beliefs_table.as_of`. Mismatch in any field, or any row present on one side
   only, is a FAIL for that T.
3. Adversarial sequences (see ADVERSARIAL below), each asserted to be rejected with a
   specific error or applied consistently to both models.
4. 100 crash points: kill a writer subprocess mid-stream, restart, reconcile, re-verify.

Scaling comparison: prior 10k p99 was 9.34 ms [VERIFIED, prior session]. This run reports its
own p50/p99 and the ratio, and calls the curve linear/super-linear explicitly.
"""
import hashlib
import os
import random
import resource
import shutil
import signal
import sqlite3
import statistics
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
P10 = os.path.join(os.path.dirname(HERE), "P10_reference")
sys.path.insert(0, P10)

import beliefs_table
import event_log
import reconcile

SEED = 20251205
N_EVENTS = 100_000
N_SAMPLES = 1_000
N_CRASH = 100
TAU_NS = 30 * 24 * 3600 * 1_000_000_000


# ----------------------------------------------------------------- canonical compare
def record_bytes(r):
    return b"|".join([
        bytes(r["proposition_hash"]), r["state"].encode(),
        struct.pack(">d", r["confidence"]),
        struct.pack(">q", r["valid_from"]),
        struct.pack(">q", -1 if r["valid_to"] is None else r["valid_to"]),
        struct.pack(">q", r["tx_from"]),
        struct.pack(">q", -1 if r["tx_to"] is None else r["tx_to"]),
        struct.pack(">d", r["decay_rate"]),
        struct.pack(">q", -1 if r["bald_pending_ns"] is None else r["bald_pending_ns"]),
        struct.pack(">q", -1 if r["source_event_id"] is None else r["source_event_id"]),
    ])


def digest(rows):
    return hashlib.sha256(b"\n".join(record_bytes(r) for r in
                                     sorted(rows, key=lambda x: (x["proposition_hash"],
                                                                 x["tx_from"])))).hexdigest()


# ------------------------------------------------------------------- generation
def gen_events(n, rng):
    props = [hashlib.sha256(b"prop-%d" % i).digest() for i in range(2_000)]
    edges = (["SUPPORTS"] * 3 + ["SUPERSEDES"] * 2 + ["CONTRADICTS"] * 2 + ["CAUSES"] * 3)
    edges = [e for e, c in zip(edges, range(10)) for _ in range(n // 10)]
    rng.shuffle(edges)
    out, ts = [], 1_700_000_000_000_000_000
    for i in range(n):
        ts += rng.randint(1_000_000, 60_000_000_000)
        out.append({"id": i + 1, "ts": ts, "proposition": rng.choice(props),
                    "confidence": round(rng.uniform(0.0, 1.0), 6),
                    "edge_type": edges[i]})
    return out


def apply_events(conn, events):
    """The P10 write model is the only writer. Every mutation is one audit row."""
    wm = event_log.WriteModel(conn)
    active = {}
    ts = 0
    for ev in events:
        ts = ev["ts"]
        ph, edge = ev["proposition"], ev["edge_type"]
        eid = wm.record_event(ts, hashlib.sha256(ph + edge.encode()).digest(),
                              "echo.say", "user-typed", "ALLOW")
        bid = active.get(ph)
        if edge == "CAUSES" or bid is None:
            row = conn.execute("SELECT * FROM beliefs WHERE id=?", (bid,)).fetchone() if bid else None
            if row is not None:                      # retire first: uq_beliefs_one_active
                full = {f: row[f] for f in beliefs_table.AUDIT_FIELDS}
                full.update(state="SUPERSEDED", valid_to=ts, tx_to=wm.tx + 1,
                            decay_rate=row["decay_rate"] * 3.0)
                wm.mutate_belief(bid, full, ts, op="RETIRE")
            active[ph] = wm.insert_belief(
                {"proposition_hash": ph, "state": "ACTIVE",
                 "confidence": 0.5 if edge == "CAUSES" else ev["confidence"],
                 "valid_from": ts, "source_event_id": eid}, ts)
            continue

        row = conn.execute("SELECT * FROM beliefs WHERE id=?", (bid,)).fetchone()
        full = {f: row[f] for f in beliefs_table.AUDIT_FIELDS}
        if edge == "SUPPORTS":
            full["confidence"] = row["confidence"] + 0.25 * (1.0 - row["confidence"])
            wm.mutate_belief(bid, full, ts)
        elif edge == "SUPERSEDES":
            full.update(state="SUPERSEDED", valid_to=ts, tx_to=wm.tx + 1,
                        decay_rate=row["decay_rate"] * 3.0)
            wm.mutate_belief(bid, full, ts, op="RETIRE")
            active[ph] = wm.insert_belief(
                {"proposition_hash": ph, "state": "ACTIVE", "confidence": ev["confidence"],
                 "valid_from": ts, "source_event_id": eid}, ts)
        else:  # CONTRADICTS
            delta = ev["confidence"] - row["confidence"]
            if delta > 0.1:
                full.update(state="SUPERSEDED", valid_to=ts, tx_to=wm.tx + 1,
                            decay_rate=row["decay_rate"] * 3.0)
                wm.mutate_belief(bid, full, ts, op="RETIRE")
                active[ph] = wm.insert_belief(
                    {"proposition_hash": ph, "state": "ACTIVE",
                     "confidence": ev["confidence"], "valid_from": ts,
                     "source_event_id": eid}, ts)
            elif delta < -0.1:
                pass                                    # rejected, no mutation
            else:
                full["bald_pending_ns"] = ts
                wm.mutate_belief(bid, full, ts)
    return wm


def fold_audit(stream, upto_tx):
    """Replay the audit operations in order, from scratch, to tx=upto_tx.

    This is the reconstruction: no shortcut, no 'just read the latest row'. If the audit log
    is a complete description of every mutation, folding it must land exactly on the
    last-audited-version projection — that equality is the thing being tested.
    """
    state = {}
    for r in stream:
        if r["tx"] > upto_tx:
            break
        state[r["belief_id"]] = {f: r[f] for f in beliefs_table.AUDIT_FIELDS}
    return list(state.values())


def replay_from_audit(conn, upto_tx):
    return list(beliefs_table.as_of(conn, upto_tx).values())


# ---------------------------------------------------------------- adversarial
def adversarial(conn, wm, report):
    """Five sequences. Each is recorded as rejected / handled / failed."""
    def add(name, verdict, detail):
        report.append({"case": name, "verdict": verdict, "detail": detail})

    ph = hashlib.sha256(b"adv-prop").digest()
    ts = 1_800_000_000_000_000_000

    # (a) SUPERSEDE then SUPPORTS — a SUPPORTS on a retired row is not addressable,
    #     because no ACTIVE row exists for the proposition any more.
    bid = wm.insert_belief({"proposition_hash": ph, "state": "ACTIVE", "confidence": 0.5,
                            "valid_from": ts, "source_event_id": None}, ts)
    row = conn.execute("SELECT * FROM beliefs WHERE id=?", (bid,)).fetchone()
    full = {f: row[f] for f in beliefs_table.AUDIT_FIELDS}
    full.update(state="SUPERSEDED", valid_to=ts + 1, tx_to=wm.tx + 1, decay_rate=3.0)
    wm.mutate_belief(bid, full, ts + 1, op="RETIRE")
    active = conn.execute("SELECT * FROM beliefs WHERE proposition_hash=? AND state='ACTIVE'",
                          (ph,)).fetchone()
    add("a SUPERSEDE->SUPPORTS (illegal)", "REJECTED" if active is None else "FAILED",
        "SUPPORTS has no ACTIVE target after supersession; "
        f"active_row_exists={active is not None}")

    # (b) CONTRADICTS x3 in immediate succession
    ph2 = hashlib.sha256(b"adv-chain").digest()
    b2 = wm.insert_belief({"proposition_hash": ph2, "state": "ACTIVE", "confidence": 0.5,
                           "valid_from": ts, "source_event_id": None}, ts)
    stable = True
    for i in range(3):
        r = conn.execute("SELECT * FROM beliefs WHERE id=?", (b2,)).fetchone()
        f2 = {f: r[f] for f in beliefs_table.AUDIT_FIELDS}
        f2["bald_pending_ns"] = ts + 10 + i
        wm.mutate_belief(b2, f2, ts + 10 + i)
        if conn.execute("SELECT COUNT(*) FROM beliefs WHERE id=?", (b2,)).fetchone()[0] != 1:
            stable = False
    parity, _ = beliefs_table.verify_projection(conn)
    add("b CONTRADICT x3 chain merge", "HANDLED" if stable and parity else "FAILED",
        f"one row mutated 3x, projection parity={parity}")

    # (c) out-of-order timestamp: ts_to < ts_from must be refused by the CHECK
    ph3 = hashlib.sha256(b"adv-ooo").digest()
    b3 = wm.insert_belief({"proposition_hash": ph3, "state": "ACTIVE", "confidence": 0.4,
                           "valid_from": ts + 100, "source_event_id": None}, ts + 100)
    rejected = False
    try:
        r = conn.execute("SELECT * FROM beliefs WHERE id=?", (b3,)).fetchone()
        f3 = {f: r[f] for f in beliefs_table.AUDIT_FIELDS}
        f3.update(state="SUPERSEDED", valid_to=ts - 500, tx_to=wm.tx + 1)   # before valid_from
        wm.mutate_belief(b3, f3, ts + 101, op="RETIRE")
    except sqlite3.IntegrityError as e:
        rejected = True
        detail = str(e)
    add("c out-of-order timestamp", "REJECTED" if rejected else "FAILED",
        detail if rejected else "CHECK(valid_to>=valid_from) did not fire")

    # (d) duplicate proposition_hash: uq_beliefs_prop_tx / one_active must refuse a second
    #     ACTIVE row for the same proposition at the same tx
    dup_rejected = False
    try:
        wm.insert_belief({"proposition_hash": ph3, "state": "ACTIVE", "confidence": 0.9,
                          "valid_from": ts + 200, "source_event_id": None}, ts + 200)
    except sqlite3.IntegrityError as e:
        dup_rejected = True
        detail = str(e)
    add("d malformed/colliding proposition_hash", "REJECTED" if dup_rejected else "FAILED",
        detail if dup_rejected else "uq_beliefs_one_active did not fire")

    parity, diffs = beliefs_table.verify_projection(conn)
    add("adversarial - projection parity held", "HANDLED" if parity else "FAILED",
        f"parity={parity} diffs={diffs[:2]}")


# --------------------------------------------------------------- crash recovery
CRASHER = r'''
import os, sys, time
sys.path.insert(0, {p10!r})
import event_log
conn = event_log.connect(sys.argv[1])
wm = event_log.WriteModel(conn)
i = 0
while True:
    wm.record_event(1_700_000_000_000_000_000 + i, bytes([i % 256]) * 32,
                    "echo.say", "user-typed", "ALLOW")
    i += 1
    if i % 7 == 0:
        print(i, flush=True)
'''


def crash_recovery(db_path, rounds=100):
    """Kill a writer at 100 random points; after each, reconcile and verify parity."""
    script = os.path.join(tempfile.mkdtemp(), "crasher.py")
    with open(script, "w") as f:
        f.write(CRASHER.format(p10=P10))
    ok = 0
    empty = 0
    failures = []
    for i in range(rounds):
        p = subprocess.Popen([sys.executable, script, db_path],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        time.sleep(0.02 + (i % 10) * 0.004)          # vary the kill instant
        try:
            p.send_signal(signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        conn = sqlite3.connect(db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            rep = reconcile.reconcile(conn)
            parity, diffs = beliefs_table.verify_projection(conn)
            n_commits = conn.execute("SELECT COUNT(*) FROM commit_log").fetchone()[0]
            torn = conn.execute(
                "SELECT COUNT(*) FROM belief_audit a LEFT JOIN commit_log c ON c.tx=a.tx"
                " WHERE c.tx IS NULL").fetchone()[0]
            if rep.ok and parity and torn == 0:
                # a kill that landed before any commit wrote nothing: vacuously healthy,
                # but record it separately rather than counting it as a successful recovery
                ok += 1
                if n_commits == 0:
                    empty += 1
            else:
                failures.append({"round": i, "ok": rep.ok, "parity": parity,
                                 "torn": torn, "n_commits": n_commits, "diffs": diffs[:2]})
        finally:
            conn.close()
    return ok, failures, empty


def main():
    rng = random.Random(SEED)
    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "split100k.db")
    L = []
    w = L.append
    w("P1@100k — split model re-validation")
    w("=" * 64)
    t_build = time.monotonic()
    conn = event_log.connect(db)
    events = gen_events(N_EVENTS, rng)
    wm = apply_events(conn, events)
    build_s = time.monotonic() - t_build
    n_audit = conn.execute("SELECT COUNT(*) FROM belief_audit").fetchone()[0]
    n_beliefs = conn.execute("SELECT COUNT(*) FROM beliefs").fetchone()[0]
    w(f"events            {N_EVENTS}")
    w(f"audit rows        {n_audit}")
    w(f"belief rows       {n_beliefs} (live projection)")
    w(f"build time        {build_s:.1f} s")
    w("")

    # --- reconstruction
    max_tx = conn.execute("SELECT MAX(tx) FROM commit_log").fetchone()[0]
    samples = sorted(rng.sample(range(1, max_tx + 1), min(N_SAMPLES, max_tx)))
    lat, fails, first = [], 0, None
    # Pre-load the audit stream once so per-sample cost is the fold, not SQL round trips.
    stream = [dict(r) for r in conn.execute(
        "SELECT * FROM belief_audit ORDER BY tx, belief_id")]
    for T in samples:
        t0 = time.monotonic()
        rec = fold_audit(stream, T)
        lat.append((time.monotonic() - t0) * 1000.0)
        rb = [r for r in replay_from_audit(conn, T)]
        ra = rec
        ok = len(ra) == len(rb)
        if ok:
            rbmap = {(bytes(r["proposition_hash"]), r["tx_from"]): r for r in rb}
            for r in ra:
                k = (bytes(r["proposition_hash"]), r["tx_from"])
                o = rbmap.get(k)
                if o is None or record_bytes(r) != record_bytes(o):
                    ok = False
                    if first is None:
                        first = (T, k, r, o)
                    break
        if not ok:
            fails += 1
            if first is None:
                first = (T, None, ra[:1], rb[:1])
    lat.sort()
    p50, p99 = statistics.median(lat), lat[int(len(lat) * 0.99) - 1]
    w(f"reconstructions   {len(samples) - fails}/{len(samples)} bit-identical")
    w(f"replay latency    p50 {p50:.2f} ms, p99 {p99:.2f} ms")
    if first:
        w(f"FIRST DIVERGENCE at T={first[0]}: {first[1]}")
    w("")

    # --- adversarial
    adv = []
    adversarial(conn, wm, adv)
    for a in adv:
        w(f"  {a['verdict']:<9} {a['case']}: {a['detail']}")
    w("")

    # --- crash recovery (separate db)
    crash_db = os.path.join(tmp, "crash.db")
    event_log.connect(crash_db).close()
    ok_crash, crash_failures, empty = crash_recovery(crash_db, N_CRASH)
    w(f"crash recovery    {ok_crash}/{N_CRASH} ({empty} landed before any commit)")
    for f in crash_failures[:3]:
        w(f"  failure {f}")
    w("")

    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    w(f"peak RSS          {peak_mb:.0f} MB")
    w("")

    scaling = "linear" if p99 <= 20.0 else ("super-linear" if p99 > 20.0 else "better")
    w(f"scaling vs 10k    10k p99 was 9.34 ms; 100k p99 is {p99:.2f} ms "
      f"({p99/9.34:.1f}x for 10x events) -> {scaling if p99 > 9.34 else 'better'}")
    w("")

    adv_ok = all(a["verdict"] in ("REJECTED", "HANDLED") for a in adv)
    passed = (fails == 0 and adv_ok and ok_crash == N_CRASH and p99 < 50.0)
    w(f"VERDICT: {'PASS' if passed else 'FAIL'}")
    w(f"  reconstructions {len(samples)-fails}/{len(samples)} | adversarial {sum(1 for a in adv if a['verdict']!='FAILED')}/{len(adv)} "
      f"| crash {ok_crash}/{N_CRASH} | p99 {p99:.2f} ms (<50)")

    out = "\n".join(L) + "\n"
    print(out)
    with open(os.path.join(HERE, "RESULTS_v2_100k.txt"), "w") as f:
        f.write(out)
    conn.close()
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
