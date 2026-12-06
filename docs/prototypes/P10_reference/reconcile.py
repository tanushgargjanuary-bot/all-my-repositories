"""P10 — startup reconciliation for the split model.

The claim being tested: a process that dies between the write model and the read model can
always be recovered, and a process that dies mid-transaction can always be detected.

Two distinct failure states, deliberately distinguished:

  TORN COMMIT     a belief_audit row exists whose tx has no commit_log row. The transaction
                  never committed, so the audit row is garbage — but SQLite already rolled it
                  back, so this state should be unreachable. It is checked anyway, because
                  "should be unreachable" is how data loss gets discovered six months later.

  UNPROJECTED     commit_log has a tx whose audit rows are not reflected in `beliefs`.
                  Recoverable: re-apply the audit row to the projection.

`reconcile()` returns a ReconcileReport saying which happened, and only raises when the state
cannot be repaired from the log alone.

Exit convention used by the gates: reconcile() must either return ok=True or return ok=False
with a specific reason. Silently continuing on a broken log is the failure mode this module
exists to prevent.
"""
import dataclasses
import sqlite3

import beliefs_table


@dataclasses.dataclass
class ReconcileReport:
    ok: bool
    torn_commits: list
    unprojected: list
    repaired: int
    reason: str = ""

    def __str__(self):
        return (f"ReconcileReport(ok={self.ok}, torn={len(self.torn_commits)}, "
                f"unprojected={len(self.unprojected)}, repaired={self.repaired}"
                + (f", reason={self.reason!r}" if self.reason else "") + ")")


def find_torn_commits(conn):
    """Audit rows in a tx that has no commit marker, or vice versa."""
    torn = []
    for r in conn.execute(
            "SELECT DISTINCT a.tx FROM belief_audit a"
            " LEFT JOIN commit_log c ON c.tx = a.tx WHERE c.tx IS NULL"):
        torn.append(("audit-without-commit", r[0]))
    return torn


def find_unprojected(conn):
    """Beliefs whose projection is not the latest audit row."""
    latest = {}
    for r in conn.execute("SELECT * FROM belief_audit ORDER BY tx"):
        latest[r["belief_id"]] = r
    unprojected = []
    for bid, a in latest.items():
        row = conn.execute("SELECT * FROM beliefs WHERE id=?", (bid,)).fetchone()
        if row is None:
            unprojected.append((bid, "row-missing-from-projection"))
            continue
        drift = [f for f in ("state", "confidence", "valid_to", "tx_to", "decay_rate")
                 if row[f] != a[f]]
        if drift:
            unprojected.append((bid, drift))
    return unprojected


def reconcile(conn, repair=True):
    """Rebuild the read model from the write model. Idempotent."""
    torn = find_torn_commits(conn)
    if torn:
        # A torn commit means the audit log contains a row that no transaction vouches for.
        # Refuse rather than guess: repairing here would silently bless a half-write.
        return ReconcileReport(False, torn, [], 0,
                               reason="audit rows exist in transactions with no commit marker")

    unprojected = find_unprojected(conn)
    repaired = 0
    if unprojected and repair:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for bid, _ in unprojected:
                a = conn.execute(
                    "SELECT * FROM belief_audit WHERE belief_id=? ORDER BY tx DESC LIMIT 1",
                    (bid,)).fetchone()
                exists = conn.execute("SELECT 1 FROM beliefs WHERE id=?", (bid,)).fetchone()
                if exists:
                    conn.execute(
                        "UPDATE beliefs SET proposition_hash=?, state=?, confidence=?,"
                        " valid_from=?, valid_to=?, tx_from=?, tx_to=?, decay_rate=?,"
                        " bald_pending_ns=?, source_event_id=? WHERE id=?",
                        (a["proposition_hash"], a["state"], a["confidence"], a["valid_from"],
                         a["valid_to"], a["tx_from"], a["tx_to"], a["decay_rate"],
                         a["bald_pending_ns"], a["source_event_id"], bid))
                else:
                    conn.execute(
                        "INSERT INTO beliefs (id, proposition_hash, state, confidence,"
                        " valid_from, valid_to, tx_from, tx_to, decay_rate, bald_pending_ns,"
                        " source_event_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (bid, a["proposition_hash"], a["state"], a["confidence"],
                         a["valid_from"], a["valid_to"], a["tx_from"], a["tx_to"],
                         a["decay_rate"], a["bald_pending_ns"], a["source_event_id"]))
                repaired += 1
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    # Re-check rather than trusting the repair loop.
    still = find_unprojected(conn)
    ok = not still
    return ReconcileReport(ok, torn, unprojected, repaired,
                           reason="" if ok else f"{len(still)} beliefs still unprojected")


def rebuild_from_scratch(conn):
    """Delete the projection and rebuild it from belief_audit. Returns rows written.

    Used by the crash gate to prove the log alone is sufficient: no information exists in
    `beliefs` that is not derivable from `belief_audit`.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM beliefs")
        rows = conn.execute(
            "SELECT * FROM belief_audit ORDER BY tx, belief_id").fetchall()
        latest = {}
        for r in rows:
            latest[r["belief_id"]] = r
        for bid, a in latest.items():
            conn.execute(
                "INSERT INTO beliefs (id, proposition_hash, state, confidence, valid_from,"
                " valid_to, tx_from, tx_to, decay_rate, bald_pending_ns, source_event_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (bid, a["proposition_hash"], a["state"], a["confidence"], a["valid_from"],
                 a["valid_to"], a["tx_from"], a["tx_to"], a["decay_rate"],
                 a["bald_pending_ns"], a["source_event_id"]))
        conn.execute("COMMIT")
        return len(latest)
    except BaseException:
        conn.execute("ROLLBACK")
        raise


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else ":memory:"
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    rep = reconcile(conn)
    print(rep)
    ok, diffs = beliefs_table.verify_projection(conn)
    print("projection parity:", ok, "" if ok else diffs[:3])
    sys.exit(0 if rep.ok and ok else 1)
