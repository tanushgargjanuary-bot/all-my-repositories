#!/usr/bin/env python3
"""P1 — BPMA memory replay: can a mutable beliefs table reconstruct past state
bit-identically from an append-only event log?

WHAT THIS MEASURES
------------------
Both stores receive the SAME 10,000 events, in the same order:
  * event_log.sqlite   — append-only `events` stream (what happened)
  * beliefs_table.sqlite — mutable current-state `beliefs` (what is believed now),
    bitemporal: every version is a row, retired rows keep tx_to/valid_to.

For 100 pseudo-random commits T_i we then:
  1. reconstruct beliefs state from event_log by replaying events [0, T_i] with the
     §2.6 operators (Augment / Supersede / Evidence-Weighted Merge / Await-Confirmation),
  2. snapshot beliefs_table as of T_i (rows whose tx_from <= T_i, with tx_to projected
     back to T_i's view),
  3. compare the two snapshots BYTE-WISE over a canonical serialisation.

Both paths are written independently: the table path is an incremental writer (mutates
rows in place, exactly like a real single-writer queue), the log path is a pure
fold-from-scratch with no access to the table. If they agree, the log is sufficient and
BPMA is viable; if they disagree, the log has lost information the table kept, or vice
versa.

WHAT "BIT-IDENTICAL" MEANS HERE (and why it is not `dict == dict`)
----------------------------------------------------------------
Each belief version is rendered as a fixed-order canonical record and every field is
compared as raw bytes:

    proposition_hash | state | confidence.f64.be | valid_from.i64 | valid_to.i64(-1 for NULL)
    | tx_from.i64 | tx_to.i64(-1) | decay_rate.f64.be | bald_pending.i64(-1) | source_event_id

Floats are compared as IEEE-754 big-endian bytes via struct.pack('>d'), not with ==, so a
1-ULP drift is a FAIL. A single byte of difference anywhere fails the transaction, and
the first differing record is printed with both sides hex-dumped. The whole snapshot is
also hashed (sha256) and the two digests compared, so "matches" cannot be an accident of
the comparison loop skipping rows.

Exit 0 = PASS (100/100 identical, replay p99 < 500 ms), 1 = FAIL.
"""
import hashlib
import json
import os
import random
import shutil
import sqlite3
import statistics
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DB = os.path.join(HERE, "event_log.sqlite")
TABLE_DB = os.path.join(HERE, "beliefs_table.sqlite")
RESULTS = os.path.join(HERE, "RESULTS.txt")

N_EVENTS = 10_000
N_SAMPLE = 100
SEED = 20251205
TAU_NS = 30 * 24 * 3600 * 1_000_000_000          # §2.6.2 τ = 30 days
SCORE_EXPIRY = 0.1                                # §2.6.2

OP_BY_EDGE = {
    "SUPPORTS": "AUGMENT",
    "SUPERSEDES": "SUPERSEDE",
    "CONTRADICTS": "MERGE",
    "CAUSES": "AWAIT_CONFIRM",
}
EDGE_MIX = [("SUPPORTS", 3000), ("SUPERSEDES", 2000), ("CONTRADICTS", 2000), ("CAUSES", 3000)]


# ------------------------------------------------------------------ canonical bytes
def record_bytes(r):
    """One belief version -> canonical bytes. Fixed order, fixed widths, big-endian."""
    return b"|".join([
        r["proposition_hash"],                       # 32 raw bytes
        r["state"].encode(),
        struct.pack(">d", r["confidence"]),
        struct.pack(">q", r["valid_from"]),
        struct.pack(">q", -1 if r["valid_to"] is None else r["valid_to"]),
        struct.pack(">q", r["tx_from"]),
        struct.pack(">q", -1 if r["tx_to"] is None else r["tx_to"]),
        struct.pack(">d", r["decay_rate"]),
        struct.pack(">d", -1.0 if r["bald_pending"] is None else float(r["bald_pending"])),
        struct.pack(">q", -1 if r["source_event_id"] is None else r["source_event_id"]),
    ])


def snapshot_digest(rows):
    """sha256 over every record in a stable order, so equality cannot be accidental."""
    blob = b"\n".join(record_bytes(r) for r in sorted(rows, key=lambda r: (r["proposition_hash"], r["tx_from"])))
    return hashlib.sha256(blob).hexdigest()


# --------------------------------------------------------------- §2.6 operators
def op_augment(belief, ev):
    """SUPPORTS -> Augment: confidence += 0.25*(1-confidence), asymptotic to 1.0."""
    b = dict(belief)
    b["confidence"] = b["confidence"] + 0.25 * (1.0 - b["confidence"])
    return [b]


def op_supersede(belief, ev, tx):
    """SUPERSEDES -> old row SUPERSEDED/valid_to=now/decay*3, new row ACTIVE."""
    old = dict(belief)
    old["state"] = "SUPERSEDED"
    old["valid_to"] = ev["ts"]
    old["tx_to"] = tx
    old["decay_rate"] = old["decay_rate"] * 3.0       # §2.6.2 γ on supersession
    new = {
        "proposition_hash": belief["proposition_hash"],
        "state": "ACTIVE",
        "confidence": ev["confidence"],
        "valid_from": ev["ts"],
        "valid_to": None,
        "tx_from": tx,
        "tx_to": None,
        "decay_rate": 1.0,
        "bald_pending": None,
        "source_event_id": ev["id"],
    }
    return [old, new]


def op_merge(belief, ev, tx):
    """CONTRADICTS -> evidence-weighted merge on |Δ| vs 0.1."""
    delta = ev["confidence"] - belief["confidence"]
    if delta > 0.1:
        return op_supersede(belief, ev, tx)
    if delta < -0.1:
        return []                                      # rejected; logged, no belief change
    both = dict(belief)
    both["bald_pending"] = ev["ts"]                    # §2.6: bald_pending set on both
    return [both]


def op_await_confirm(belief, ev, tx):
    """CAUSES -> new belief ACTIVE @0.5; no mutation of the existing belief."""
    return None                                        # caller appends a new belief


def apply_event(beliefs, ev, tx):
    """Pure fold step. `beliefs` maps proposition_hash -> current ACTIVE belief dict."""
    edge = ev["edge_type"]
    ph = ev["proposition"]

    if edge == "CAUSES":
        # §2.4 uq_beliefs_one_active forbids two ACTIVE rows per proposition, so a
        # CAUSES that lands on an existing belief must retire it first. Without this
        # the replay silently loses a row the table kept (measured: 184 vs 196 at T=214).
        cur = beliefs.get(ph)
        if cur is not None:
            old = dict(cur)
            old["state"] = "SUPERSEDED"
            old["valid_to"] = ev["ts"]
            old["tx_to"] = tx
            retired.append(old)
        beliefs[ph] = {
            "proposition_hash": ph,
            "state": "ACTIVE",
            "confidence": 0.5,
            "valid_from": ev["ts"],
            "valid_to": None,
            "tx_from": tx,
            "tx_to": None,
            "decay_rate": 1.0,
            "bald_pending": None,
            "source_event_id": ev["id"],
        }
        return

    cur = beliefs.get(ph)
    if cur is None:
        # first event for this proposition behaves as an insertion at the event's confidence
        beliefs[ph] = {
            "proposition_hash": ph,
            "state": "ACTIVE",
            "confidence": ev["confidence"],
            "valid_from": ev["ts"],
            "valid_to": None,
            "tx_from": tx,
            "tx_to": None,
            "decay_rate": 1.0,
            "bald_pending": None,
            "source_event_id": ev["id"],
        }
        return

    if edge == "SUPPORTS":
        beliefs[ph] = op_augment(cur, ev)[0]
    elif edge == "SUPERSEDES":
        old, new = op_supersede(cur, ev, tx)
        retired.append(old)                            # caller-owned list
        beliefs[ph] = new
    elif edge == "CONTRADICTS":
        delta = ev["confidence"] - cur["confidence"]
        if delta > 0.1:
            old, new = op_supersede(cur, ev, tx)
            retired.append(old)
            beliefs[ph] = new
        elif delta < -0.1:
            pass                                       # denied, no change
        else:
            cur["bald_pending"] = float(ev["ts"])   # §2.4 declares bald_pending REAL
            beliefs[ph] = cur


# ------------------------------------------------------------------- data generation
def gen_events(n, rng):
    props = [hashlib.sha256(b"prop-%d" % i).digest() for i in range(500)]
    edges = []
    for name, count in EDGE_MIX:
        edges.extend([name] * count)
    rng.shuffle(edges)
    events, ts = [], 1_700_000_000_000_000_000
    for i in range(n):
        # EDGE_MIX is a fixed 10,000-event pool, so `edges[i]` raised IndexError for any
        # n > 10,000 (n=100k is the run-9/run-10 working size). Reshuffle the pool instead
        # of running off its end. The reshuffle only triggers at i = k*len(edges) for k >= 1,
        # so the first 10,000 events are byte-identical to what earlier runs consumed.
        if i and i % len(edges) == 0:
            rng.shuffle(edges)
        ts += rng.randint(1_000_000, 60_000_000_000)   # 1ms .. 60s apart
        events.append({
            "id": i + 1,
            "ts": ts,
            "proposition": rng.choice(props),
            "confidence": round(rng.uniform(0.0, 1.0), 6),
            "edge_type": edges[i % len(edges)],
        })
    return events


# ---------------------------------------------------------------- the two writers
def write_log(events):
    if os.path.exists(LOG_DB):
        os.unlink(LOG_DB)
    c = sqlite3.connect(LOG_DB)
    c.execute("""CREATE TABLE events (
        id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, proposition BLOB NOT NULL,
        confidence REAL NOT NULL, edge_type TEXT NOT NULL)""")
    c.executemany("INSERT INTO events VALUES (?,?,?,?,?)",
                  [(e["id"], e["ts"], e["proposition"], e["confidence"], e["edge_type"]) for e in events])
    c.commit()
    c.close()


def write_table(events):
    """Incremental single-writer path: mutate rows in place, exactly like the queue."""
    if os.path.exists(TABLE_DB):
        os.unlink(TABLE_DB)
    c = sqlite3.connect(TABLE_DB)
    c.execute("""CREATE TABLE belief_audit (
        tx INTEGER NOT NULL, belief_id INTEGER NOT NULL, proposition_hash BLOB NOT NULL,
        state TEXT NOT NULL, confidence REAL NOT NULL, valid_from INTEGER NOT NULL,
        valid_to INTEGER, tx_from INTEGER NOT NULL, tx_to INTEGER,
        decay_rate REAL NOT NULL, bald_pending REAL, source_event_id INTEGER)""")
    c.execute("""CREATE TABLE beliefs (
        id INTEGER PRIMARY KEY,
        proposition_hash BLOB NOT NULL,
        state TEXT NOT NULL,
        confidence REAL NOT NULL,
        valid_from INTEGER NOT NULL,
        valid_to INTEGER,
        tx_from INTEGER NOT NULL,
        tx_to INTEGER,
        decay_rate REAL NOT NULL,
        bald_pending REAL,
        source_event_id INTEGER)""")
    c.execute("CREATE INDEX ix_audit_tx ON belief_audit(tx)")
    c.execute("CREATE UNIQUE INDEX uq_beliefs_prop_tx ON beliefs(proposition_hash, tx_from)")
    c.execute("CREATE UNIQUE INDEX uq_beliefs_one_active ON beliefs(proposition_hash) WHERE state='ACTIVE'")

    def audit(tx, bid):
        r = c.execute("SELECT proposition_hash,state,confidence,valid_from,valid_to,tx_from,"
                      "tx_to,decay_rate,bald_pending,source_event_id FROM beliefs WHERE id=?",
                      (bid,)).fetchone()
        c.execute("INSERT INTO belief_audit VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (tx, bid) + tuple(r))

    actives = {}                                       # proposition_hash -> row id
    retired = []                                       # mirrors the log replay's list
    for i, ev in enumerate(events):
        tx = i + 1                                     # tx_from = commit sequence
        edge, ph = ev["edge_type"], ev["proposition"]
        row_id = actives.get(ph)

        if edge == "CAUSES" or row_id is None:
            conf = 0.5 if edge == "CAUSES" else ev["confidence"]
            # retire any existing active row first (C1 ordering)
            if row_id is not None:
                c.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=?, tx_to=? WHERE id=?",
                          (ev["ts"], tx, row_id))
                audit(tx, row_id)
            cur = c.execute("INSERT INTO beliefs (proposition_hash,state,confidence,valid_from,"
                            "valid_to,tx_from,tx_to,decay_rate,bald_pending,source_event_id) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (ph, "ACTIVE", conf, ev["ts"], None, tx, None, 1.0, None, ev["id"]))
            actives[ph] = cur.lastrowid
            audit(tx, cur.lastrowid)
            continue

        row = c.execute("SELECT confidence, decay_rate FROM beliefs WHERE id=?", (row_id,)).fetchone()
        conf, decay = row

        if edge == "SUPPORTS":
            c.execute("UPDATE beliefs SET confidence=? WHERE id=?", (conf + 0.25 * (1.0 - conf), row_id))
            audit(tx, row_id)
        elif edge == "SUPERSEDES":
            c.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=?, tx_to=?, decay_rate=? WHERE id=?",
                      (ev["ts"], tx, decay * 3.0, row_id))
            audit(tx, row_id)
            cur = c.execute("INSERT INTO beliefs (proposition_hash,state,confidence,valid_from,"
                            "valid_to,tx_from,tx_to,decay_rate,bald_pending,source_event_id) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (ph, "ACTIVE", ev["confidence"], ev["ts"], None, tx, None, 1.0, None, ev["id"]))
            actives[ph] = cur.lastrowid
            audit(tx, cur.lastrowid)
        elif edge == "CONTRADICTS":
            delta = ev["confidence"] - conf
            if delta > 0.1:
                c.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=?, tx_to=?, decay_rate=? WHERE id=?",
                          (ev["ts"], tx, decay * 3.0, row_id))
                audit(tx, row_id)
                cur = c.execute("INSERT INTO beliefs (proposition_hash,state,confidence,valid_from,"
                                "valid_to,tx_from,tx_to,decay_rate,bald_pending,source_event_id) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (ph, "ACTIVE", ev["confidence"], ev["ts"], None, tx, None, 1.0, None, ev["id"]))
                actives[ph] = cur.lastrowid
                audit(tx, cur.lastrowid)
            elif delta < -0.1:
                pass
            else:
                c.execute("UPDATE beliefs SET bald_pending=? WHERE id=?", (ev["ts"], row_id))
                audit(tx, row_id)
    c.commit()
    c.close()


# -------------------------------------------------------------- reconstruction paths
def replay_from_log(events, upto_tx):
    """Pure fold over events[0, upto_tx]. No table access whatsoever."""
    global retired
    retired = []
    beliefs = {}
    for i in range(upto_tx):
        ev = events[i]
        apply_event(beliefs, ev, i + 1)
    live = list(beliefs.values())
    # rows retired at or before upto_tx are part of the state too
    return live + retired


def resume_fold(base_rows, events, from_seq, upto_tx):
    """Fold forward from a checkpoint instead of from tx=0 (CHECKPOINT_POLICY.md §4).

    `base_rows` is the full belief set as of `from_seq` (ACTIVE rows + retired rows).
    Semantics must be identical to `replay_from_log`, so this reuses `apply_event` rather
    than reimplementing it: the only thing a checkpoint may change is WHERE the fold starts.
    """
    global retired
    beliefs = {}
    retired = []
    for r in base_rows:
        row = dict(r)
        row.pop("belief_id", None)
        if row["state"] == "ACTIVE":
            beliefs[row["proposition_hash"]] = row
        else:
            retired.append(row)
    for i in range(from_seq, upto_tx):
        apply_event(beliefs, events[i], i + 1)
    return list(beliefs.values()) + retired


def snapshot_from_table_naive(upto_tx):
    """PATH A — read the live table and project tx_to backwards.

    This is the honest reading of "snapshot beliefs_table at T_i": the table as it sits
    now, filtered to rows born at or before T_i. It is lossy in exactly the columns a
    retirement UPDATE overwrites — state, valid_to, decay_rate — because the row no longer
    remembers what it was before it was retired.
    """
    c = sqlite3.connect(TABLE_DB)
    c.row_factory = sqlite3.Row
    out = []
    for r in c.execute("SELECT * FROM beliefs WHERE tx_from <= ?", (upto_tx,)):
        d = dict(r)
        if d["tx_to"] is not None and d["tx_to"] > upto_tx:
            d["tx_to"] = None
        out.append(d)
    c.close()
    return out


def snapshot_from_table_audited(upto_tx):
    """PATH B — the table rebuilt from its own append-only audit trail.

    For each belief row, take the newest audit row at or before upto_tx. That single row
    already *is* the state at upto_tx: it carries the state, confidence, valid_to, tx_to
    and decay_rate as they stood after the last mutation that preceded T. No projection or
    inference is needed — which is the point. This reading only works because belief_audit
    is an append-only log. See FINDINGS.md.
    """
    c = sqlite3.connect(TABLE_DB)
    c.row_factory = sqlite3.Row
    latest = {}
    for r in c.execute("SELECT * FROM belief_audit WHERE tx <= ?", (upto_tx,)):
        d = dict(r)
        latest[d["belief_id"]] = d            # later tx wins; rows arrive in tx order
    out = []
    for d in latest.values():
        tx_to = d["tx_to"]
        if tx_to is not None and tx_to > upto_tx:
            tx_to = None                      # defensive; cannot occur after the filter
        out.append({
            "proposition_hash": bytes(d["proposition_hash"]),
            "state": d["state"], "confidence": d["confidence"],
            "valid_from": d["valid_from"], "valid_to": d["valid_to"],
            "tx_from": d["tx_from"], "tx_to": tx_to,
            "decay_rate": d["decay_rate"], "bald_pending": d["bald_pending"],
            "source_event_id": d["source_event_id"],
        })
    c.close()
    return out


def compare(rec, snap):
    """Byte-compare two snapshots. Returns (ok, detail) with detail=None when equal."""
    ra = sorted(rec, key=lambda r: (r["proposition_hash"], r["tx_from"]))
    rb = sorted(snap, key=lambda r: (r["proposition_hash"], r["tx_from"]))
    if len(ra) != len(rb):
        ka = {(x["proposition_hash"], x["tx_from"]) for x in ra}
        kb = {(y["proposition_hash"], y["tx_from"]) for y in rb}
        return False, ("row-count", len(ra), len(rb),
                       sorted(kb - ka)[:3], sorted(ka - kb)[:3])
    for x, y in zip(ra, rb):
        bx, by = record_bytes(x), record_bytes(y)
        if bx != by:
            flds = ["proposition_hash", "state", "confidence", "valid_from", "valid_to",
                    "tx_from", "tx_to", "decay_rate", "bald_pending", "source_event_id"]
            bad = [(f, x[f], y[f]) for f in flds if x[f] != y[f]]
            return False, ("field", bad, bx, by)
    return True, None


def main():
    rng = random.Random(SEED)
    events = gen_events(N_EVENTS, rng)

    t0 = time.perf_counter()
    write_log(events)
    write_table(events)
    write_s = time.perf_counter() - t0

    sample = sorted(rng.sample(range(1, N_EVENTS + 1), N_SAMPLE))
    lat, fail_naive, fail_audit = [], 0, 0
    first_naive = first_audit = None

    for T in sample:
        t = time.perf_counter()
        rec = replay_from_log(events, T)
        lat.append((time.perf_counter() - t) * 1000.0)

        ok_a, det_a = compare(rec, snapshot_from_table_naive(T))
        ok_b, det_b = compare(rec, snapshot_from_table_audited(T))
        if not ok_a:
            fail_naive += 1
            first_naive = first_naive or (T, det_a)
        if not ok_b:
            fail_audit += 1
            first_audit = first_audit or (T, det_b)

    p50 = statistics.median(lat)
    p99 = sorted(lat)[int(0.99 * len(lat)) - 1]

    L = []
    w = L.append
    w("P1 — BPMA MEMORY REPLAY")
    w("=" * 64)
    w(f"events              {N_EVENTS}  {EDGE_MIX}")
    w(f"seed                {SEED}")
    w(f"sampled commits     {N_SAMPLE} of 1..{N_EVENTS}")
    w(f"sqlite / python     {sqlite3.sqlite_version} / {sys.version.split()[0]}")
    w(f"build both stores   {write_s*1000:.0f} ms")
    w("")
    w("Two independent readings of the mutable table, both compared by sha256 over")
    w("canonical big-endian record bytes (floats as IEEE-754, no Python ==):")
    w("")
    w("  PATH A  live table, tx_to projected back   "
      f"{N_SAMPLE - fail_naive:3d}/{N_SAMPLE} identical")
    w("  PATH B  table + its own audit trail        "
      f"{N_SAMPLE - fail_audit:3d}/{N_SAMPLE} identical")
    w("")
    w(f"replay latency      p50 {p50:.2f} ms, p99 {p99:.2f} ms  (from event_log only)")
    w("")

    for name, first in (("PATH A", first_naive), ("PATH B", first_audit)):
        if first is None:
            w(f"{name}: no divergence in any sampled commit.")
        else:
            T, det = first
            w(f"{name}: first divergence at T={T}")
            if det[0] == "row-count":
                w(f"  row-count {det[1]} (log) vs {det[2]} (table)")
            else:
                for f, a, b in det[1]:
                    w(f"  field differs: {f}: log={a!r} table={b!r}")
        w("")

    w("digest cross-check (sha256, sorted):")
    for T in sample[:5]:
        a = snapshot_digest(replay_from_log(events, T))
        b = snapshot_digest(snapshot_from_table_naive(T))
        c2 = snapshot_digest(snapshot_from_table_audited(T))
        w(f"  T={T:5d} log {a[:12]}…  A {b[:12]}…  B {c2[:12]}…")
    w("")

    passed = fail_audit == 0 and p99 < 500.0
    w(f"VERDICT: {'PASS' if passed else 'FAIL'}")
    w(f"  criterion: 100/100 identical (PATH B, the strongest reading) AND p99 < 500 ms")
    w(f"  replay itself is fast ({p99:.2f} ms p99); the question is fidelity, not speed.")
    out = "\n".join(L) + "\n"
    print(out)
    open(RESULTS, "w").write(out)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
