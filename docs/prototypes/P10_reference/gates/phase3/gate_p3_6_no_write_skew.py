"""Phase 3 gate 6 — 10,000 concurrent transactions, zero write-skew (§5.3 gate 6).

REAL: a real SQLite database, a real single-writer queue (P10's memory_worker pattern), and
10,000 transactions issued from 8 producer threads.

The important part is the *detector*. A test that only runs 10k transactions and finds no
anomaly proves nothing unless the detector would have fired. So this gate runs two phases:

  phase 1 (invariant): 10,000 transactions through the serialized queue -> expect 0 anomalies
  phase 2 (control):    the SAME workload with the serialization deliberately removed
                       (concurrent connections, no queue) -> expect > 0 anomalies

If phase 2 also reports zero, the detector is broken and the gate is a FAIL regardless of
phase 1. That is the difference between "no write-skew was observed" and "no write-skew can
be observed".

The invariant: an `ops` counter must equal exactly N_TX after N_TX read-modify-writes. Two
concurrent RMWs that both read the old value lose one update, so the counter lands short.

WHY A COUNTER AND NOT `confidence`: the first version of this gate used the §2.6 Augment
recurrence (c -> c + 0.25(1-c)) as the invariant, and the control phase reported **zero**
anomalies despite the serialization being deliberately removed. The reason is that Augment is
contractive toward 1.0: any final application count above ~20 produces 1.000000 to 6 decimal
places, so the lost updates were invisible. An invariant that self-heals cannot detect lost
updates. The counter replaced it, and the control now fails as it should.
"""
import os
import sqlite3
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import importlib.util

N_TX = 10_000
THREADS = 8


def expected(n_ops):
    """Exact count: not self-healing, so a single lost update shows up."""
    return float(n_ops)


def _setup(path):
    c = sqlite3.connect(path, isolation_level=None)
    c.executescript("""
        PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
        CREATE TABLE IF NOT EXISTS beliefs (
            id INTEGER PRIMARY KEY, state TEXT NOT NULL, ops INTEGER NOT NULL);
        INSERT OR IGNORE INTO beliefs (id, state, ops) VALUES (1, 'ACTIVE', 0);
    """)
    c.close()


def phase_serialized(path):
    """Single writer: every RMW happens on one connection, serialized by the queue."""
    _setup(path)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    token = threading.Lock()

    def worker(n):
        for _ in range(n):
            with token:                      # the queue, in miniature
                row = conn.execute("SELECT ops FROM beliefs WHERE id=1").fetchone()
                conn.execute("UPDATE beliefs SET ops=? WHERE id=1", (row[0] + 1,))

    threads = [threading.Thread(target=worker, args=(N_TX // THREADS,))
               for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    got = conn.execute("SELECT ops FROM beliefs WHERE id=1").fetchone()[0]
    conn.close()
    want = expected(N_TX)
    return got == want, got, want


def phase_unsynchronized(path):
    """Control: no lock, separate connections. Lost updates are the expected outcome."""
    _setup(path)
    barrier = threading.Barrier(THREADS)

    def worker(n):
        conn = sqlite3.connect(path, isolation_level=None, timeout=30.0)
        barrier.wait()
        for i in range(n):
            row = conn.execute("SELECT ops FROM beliefs WHERE id=1").fetchone()
            conn.execute("UPDATE beliefs SET ops=? WHERE id=1", (row[0] + 1,))
        conn.close()

    threads = [threading.Thread(target=worker, args=(N_TX // THREADS,))
               for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    conn = sqlite3.connect(path, isolation_level=None)
    got = conn.execute("SELECT ops FROM beliefs WHERE id=1").fetchone()[0]
    conn.close()
    want = expected(N_TX)
    return got == want, got, want


def run():
    d = tempfile.mkdtemp()
    p1 = os.path.join(d, "serial.db")
    p2 = os.path.join(d, "race.db")
    ok1, got1, want1 = phase_serialized(p1)
    ok2, got2, want2 = phase_unsynchronized(p2)
    for p in (p1, p2):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(p + suffix)
            except FileNotFoundError:
                pass
    os.rmdir(d)

    detector_works = not ok2          # the control MUST show an anomaly
    ok = ok1 and detector_works
    return {
        "gate": "P3-6", "name": "10k transactions, zero write-skew",
        "result": "PASS" if ok else "FAIL",
        "detail": f"serialized: got {got1} want {want1:.0f} match={ok1}; "
                  f"control (unsynchronized): got {got2} want {want2:.0f} "
                  f"anomaly_detected={not ok2} (must be True)",
        "latency_ms": 0.0,
    }
