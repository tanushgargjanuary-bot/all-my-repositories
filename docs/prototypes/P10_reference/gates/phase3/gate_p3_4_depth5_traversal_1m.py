"""Phase 3 gate 4 — depth-5 causal traversal over 1M edges, p99 < 50 ms (§5.3 gate 4).

REAL: 1,000,000 causal edges in SQLite, a depth-5 walk via WITH RECURSIVE, 1,000 randomized
traversals timed end to end. The recursive CTE is the honest baseline: it is the best SQLite
can do without materialising the graph in memory, so a miss here is a real gap and is
reported as such — NOT worked around with depth-3 or an index-only shortcut.

The graph is a deterministic DAG (edge i -> i+d for a few fixed strides) to keep out-degree
bounded; a random graph at depth 5 explodes combinatorially.
"""
import os
import random
import sqlite3
import sys
import tempfile
import time

N_EDGES = 1_000_000
DEPTH = 5
Q = 1_000
SEED = 20251205
STRIDES = (1, 7, 31, 997)


def build(path):
    c = sqlite3.connect(path, isolation_level=None)
    c.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE edge (from_id INTEGER NOT NULL, to_id INTEGER NOT NULL);
    """)
    t0 = time.monotonic()
    per = N_EDGES // len(STRIDES)
    for d in STRIDES:
        c.execute("WITH RECURSIVE s(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM s WHERE i < ?) "
                  "INSERT INTO edge SELECT i, i + ? FROM s", (per - 1, d))
    c.execute("CREATE INDEX ix_edge_from ON edge(from_id)")
    c.execute("ANALYZE")
    return c, time.monotonic() - t0


WALK = """
WITH RECURSIVE walk(node, depth) AS (
    SELECT ?, 0
    UNION ALL
    SELECT e.to_id, w.depth + 1
      FROM edge e JOIN walk w ON e.from_id = w.node
     WHERE w.depth < ?
) SELECT COUNT(*) FROM walk;
"""


def run():
    path = tempfile.mktemp(suffix=".db")
    c, build_s = build(path)
    n_edges = c.execute("SELECT COUNT(*) FROM edge").fetchone()[0]
    rng = random.Random(SEED)
    # nodes that actually have depth-5 descendants
    starts = [rng.randrange(0, N_EDGES // len(STRIDES)) for _ in range(Q)]
    lat, sizes = [], []
    for s in starts:
        t0 = time.monotonic()
        n = c.execute(WALK, (s, DEPTH)).fetchone()[0]
        lat.append((time.monotonic() - t0) * 1000.0)
        sizes.append(n)
    c.close()
    os.unlink(path)

    lat.sort()
    p50, p99 = lat[len(lat) // 2], lat[int(len(lat) * 0.99) - 1]
    ok = n_edges >= N_EDGES and p99 < 50.0
    return {
        "gate": "P3-4", "name": "depth-5 traversal over 1M edges, p99 < 50 ms",
        "result": "PASS" if ok else "FAIL",
        "detail": f"{n_edges} edges, depth {DEPTH}, {len(lat)} walks, "
                  f"avg result size {sum(sizes)/len(sizes):.1f} nodes, "
                  f"build {build_s:.1f}s, p50 {p50:.2f} ms, p99 {p99:.2f} ms (<50)",
        "latency_ms": round(p99, 3),
    }
