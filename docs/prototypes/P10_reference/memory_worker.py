"""P10 — SQLite single writer draining a queue.

The §2.4 invariant is "one transaction commits at a time". This process is that one
committer: the orchestrator hands it mutations, it applies them through event_log.WriteModel,
and a second connection can only read. Gate 2 asserts `causal_seq` monotonicity across this
queue, which is why the sequence is assigned here and not by the caller.

REAL: the queue, the ordering, the gap-permitting monotonicity.
NOT MODELLED: batching, back-pressure limits, WAL checkpoint policy.
"""
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_log


class MemoryWorker:
    """The connection is created on the calling thread but used on the worker thread, so
    `check_same_thread` must be off. That is safe here *because* this class is the single
    writer — the flag is not a licence for concurrent use."""

    def __init__(self, db_path="ultron.db"):
        import sqlite3
        self.conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False,
                                    timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(event_log.SCHEMA)
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.wm = event_log.WriteModel(self.conn)
        self.q = queue.Queue(maxsize=64)
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self.committed = 0
        self.errors = []

    def start(self):
        self._t.start()

    def submit(self, kind, **kw):
        """Blocking put: the bounded queue is the back-pressure (§2.4)."""
        self.q.put((kind, kw))

    def flush(self, timeout=5.0):
        deadline = time.monotonic() + timeout
        while not self.q.empty() and time.monotonic() < deadline:
            time.sleep(0.005)
        while threading.active_count() > 1 and time.monotonic() < deadline:
            break

    def _run(self):
        while not self._stop.is_set():
            try:
                kind, kw = self.q.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                if kind == "event":
                    self.wm.record_event(**kw)
                elif kind == "insert":
                    self.wm.insert_belief(kw["belief"], kw["ts_ns"])
                elif kind == "mutate":
                    self.wm.mutate_belief(kw["belief_id"], kw["changes"], kw["ts_ns"])
                elif kind == "supersede":
                    self.wm.supersede(kw["old_id"], kw["new_belief"], kw["ts_ns"])
                self.committed += 1
            except Exception as e:            # noqa: BLE001 — recorded, not swallowed
                self.errors.append(repr(e))
            finally:
                self.q.task_done()

    def causal_seqs(self):
        return [r[0] for r in self.conn.execute(
            "SELECT causal_seq FROM events ORDER BY causal_seq")]

    def stop(self):
        self._stop.set()
        self._t.join(timeout=2)
        self.conn.close()
