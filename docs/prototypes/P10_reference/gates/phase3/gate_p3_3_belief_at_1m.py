"""Phase 3 gate 3 — belief_at(agent, timestamp) over 1M beliefs, p99 < 10 ms (§5.3 gate 3).

REAL: 1,000,000 belief rows in SQLite, 1,000 randomized belief_at queries timed end to end,
index used (verified by EXPLAIN QUERY PLAN so a table scan cannot masquerade as a fast path).

This is the first gate where the *store* is the thing under test, so the schema and index
are the subject, not a stub. Rows are generated in SQL (recursive CTE) because inserting 1M
rows from Python would take longer than the gate's whole budget.

NOT a stub: nothing. NOT MEASURED: p99 on the Rust/rusqlite implementation.
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import random
import sqlite3

N = 1_000_000
Q = 1_000
SEED = 20251205


def build(path):
    c = sqlite3.connect(path, isolation_level=None)
    c.executescript("""
        PRAGMA journal_mode=OFF;
        PRAGMA synchronous=OFF;
        CREATE TABLE beliefs (
            id INTEGER PRIMARY KEY,
            agent TEXT NOT NULL,
            proposition_hash BLOB NOT NULL,
            state TEXT NOT NULL,
            confidence REAL NOT NULL,
            valid_from INTEGER NOT NULL,
            valid_to INTEGER,
            tx_from INTEGER NOT NULL,
            tx_to INTEGER
        );
    """)
    t0 = time.monotonic()
    c.execute("WITH RECURSIVE s(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM s WHERE i < ?) "
              "INSERT INTO beliefs (agent, proposition_hash, state, confidence, valid_from,"
              " valid_to, tx_from, tx_to) "
              "SELECT 'agent-' || (i % 7), randomblob(32),"
              " CASE i % 10 WHEN 0 THEN 'SUPERSEDED' ELSE 'ACTIVE' END,"
              " (i % 100) / 100.0, 1700000000000000000 + i * 1000, NULL, i, NULL FROM s", (N,))
    build_s = time.monotonic() - t0
    t1 = time.monotonic()
    c.execute("CREATE INDEX ix_belief_at ON beliefs(agent, tx_from)")
    index_s = time.monotonic() - t1
    c.execute("ANALYZE")
    return c, build_s, index_s


def run():
    path = tempfile.mktemp(suffix=".db")
    c, build_s, index_s = build(path)
    rng = random.Random(SEED)

    plan = c.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM beliefs WHERE agent=? AND tx_from<=? "
        "ORDER BY tx_from DESC LIMIT 1", ("agent-3", 999999)).fetchall()
    uses_index = any("ix_belief_at" in str(row) for row in plan)

    lat = []
    hits = 0
    for _ in range(Q):
        agent = f"agent-{rng.randrange(7)}"
        ts = rng.randrange(1_700_000_000_000_000_000, 1_700_000_000_000_000_000 + N * 1000)
        t0 = time.monotonic()
        row = c.execute(
            "SELECT confidence FROM beliefs WHERE agent=? AND tx_from<=? "
            "ORDER BY tx_from DESC LIMIT 1", (agent, ts)).fetchone()
        lat.append((time.monotonic() - t0) * 1000.0)
        hits += row is not None
    c.close()
    os.unlink(path)

    lat.sort()
    p50, p99 = lat[len(lat) // 2], lat[int(len(lat) * 0.99) - 1]
    ok = uses_index and p99 < 10.0 and hits == Q
    return {
        "gate": "P3-3", "name": "belief_at over 1M beliefs, p99 < 10 ms",
        "result": "PASS" if ok else "FAIL",
        "detail": f"{N} rows, {Q} queries, hits {hits}/{Q}, index_used={uses_index}, "
                  f"build {build_s:.1f}s + index {index_s:.1f}s, p50 {p50:.3f} ms, p99 {p99:.3f} ms (<10)",
        "latency_ms": round(p99, 3),
    }
