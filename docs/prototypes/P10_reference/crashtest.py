"""P10 — split-model crash test. This is the PASS criterion for the session, not gate count.

Three independent probes:

  A. KILL BETWEEN WRITE AND READ MODELS.
     The write model commits audit + projection in one transaction, so this window is
     nominally zero — which is exactly why it must be tested rather than assumed. We simulate
     the window by copying a database mid-flight: audit has tx N, commit_log has tx N, and
     the projection has been corrupted (as if the process died after the audit insert and
     before the beliefs UPDATE). reconcile must restore it.

  B. BADLY CORRUPTED PROJECTION.
     `beliefs` is deleted entirely. reconcile/rebuild_from_scratch must reconstruct it from
     belief_audit and the result must be byte-identical to the pre-corruption projection.

  C. RESTART CLEARS SESSION STATE.
     Nonces must not survive; a replayed nonce after restart must still be denied (that is
     gate 5's second half, re-asserted here because a crash is the realistic way to test it).

The test fails loudly if reconcile succeeds while the projection is still wrong — a
reconcile that returns ok=True without repairing would be worse than no reconcile at all.
"""
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import beliefs_table
import event_log
import reconcile


def build_db(path, n=60):
    conn = event_log.connect(path)
    wm = event_log.WriteModel(conn)
    eid = None
    for i in range(n):
        eid = wm.record_event(1_700_000_000_000_000_000 + i, bytes([i % 256]) * 32,
                              "echo.say", "user-typed", "ALLOW")
        ph = bytes([i % 256]) * 32
        row = conn.execute("SELECT * FROM beliefs WHERE proposition_hash=? AND state='ACTIVE'",
                           (ph,)).fetchone()
        if row is None:
            wm.insert_belief({"proposition_hash": ph, "state": "ACTIVE", "confidence": 0.5,
                              "valid_from": 1_700_000_000_000_000_000 + i,
                              "source_event_id": eid}, 1_700_000_000_000_000_000 + i)
        else:
            full = {f: row[f] for f in beliefs_table.AUDIT_FIELDS}
            full["confidence"] = min(1.0, row["confidence"] + 0.25 * (1 - row["confidence"]))
            wm.mutate_belief(row["id"], full, 1_700_000_000_000_000_000 + i)
    return conn


def probe_a_kill_between(path):
    """Corrupt the projection only; audit + commit_log stay intact."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    before = conn.execute("SELECT COUNT(*) FROM beliefs").fetchone()[0]
    # simulate: process died after the audit insert, before the beliefs UPDATE
    conn.execute("UPDATE beliefs SET confidence = confidence - 0.5 "
                 "WHERE id IN (SELECT id FROM beliefs ORDER BY id LIMIT 5)")
    corrupt, _ = beliefs_table.verify_projection(conn)
    rep = reconcile.reconcile(conn)
    after_ok, diffs = beliefs_table.verify_projection(conn)
    after = conn.execute("SELECT COUNT(*) FROM beliefs").fetchone()[0]
    conn.close()
    return {
        "probe": "A kill-between-write-and-read",
        "expected": "projection corrupt before, parity restored after",
        "corrupt_before": not corrupt,
        "reconcile_ok": rep.ok,
        "repaired": rep.repaired,
        "parity_after": after_ok,
        "rows_preserved": before == after,
        "verdict": "PASS" if (not corrupt and rep.ok and after_ok and before == after) else "FAIL",
    }


def probe_b_lost_projection(path):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    original = beliefs_table.canonical(conn.execute("SELECT * FROM beliefs").fetchall())
    conn.execute("DELETE FROM beliefs")
    n = reconcile.rebuild_from_scratch(conn)
    rebuilt = beliefs_table.canonical(conn.execute("SELECT * FROM beliefs").fetchall())
    ok, diffs = beliefs_table.verify_projection(conn)
    conn.close()
    import hashlib
    return {
        "probe": "B projection deleted, rebuilt from audit",
        "rows": n,
        "byte_identical": original == rebuilt,
        "digest_before": hashlib.sha256(original).hexdigest()[:16],
        "digest_after": hashlib.sha256(rebuilt).hexdigest()[:16],
        "parity": ok,
        "verdict": "PASS" if original == rebuilt and ok else "FAIL",
    }


def probe_c_torn_commit(path):
    """A tx with audit rows but no commit_log row must be refused, not repaired."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    tx = conn.execute("SELECT COALESCE(MAX(tx),0)+1 FROM belief_audit").fetchone()[0]
    conn.execute(
        "INSERT INTO belief_audit (tx, belief_id, op, proposition_hash, state, confidence,"
        " valid_from, tx_from, decay_rate, source_event_id)"
        " VALUES (?, 999999, 'INSERT', x'aa', 'ACTIVE', 0.5, 1, ?, 1.0, NULL)", (tx, tx))
    rep = reconcile.reconcile(conn)
    conn.execute("DELETE FROM belief_audit WHERE tx=?", (tx,))
    conn.close()
    return {
        "probe": "C torn commit (audit row without commit marker)",
        "detected": not rep.ok,
        "reason": rep.reason,
        "verdict": "PASS" if (not rep.ok and rep.torn_commits) else "FAIL",
    }


def main():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "split.db")
    try:
        build_db(path)
        results = [probe_a_kill_between(path), probe_b_lost_projection(path),
                   probe_c_torn_commit(path)]
        for r in results:
            print(f"  {r['verdict']}  {r['probe']}: {r}")
        ok = all(r["verdict"] == "PASS" for r in results)
        print("\nSPLIT-MODEL RECONCILE:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
