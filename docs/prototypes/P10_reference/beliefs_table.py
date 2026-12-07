"""P10 — the read model.

`beliefs` is a PROJECTION of `belief_audit`, not a second source of truth. It exists so
that "what is currently believed" is one indexed lookup instead of a fold over history,
and `uq_beliefs_one_active` makes that question well-defined.

Read-side queries at a past transaction T read `belief_audit` (the newer of the two
readings in P1's PATH A / PATH B split), because `beliefs` has already forgotten what
each row looked like before its retirement UPDATE.
"""
import sqlite3

AUDIT_FIELDS = ("proposition_hash", "state", "confidence", "valid_from", "valid_to",
                "tx_from", "tx_to", "decay_rate", "bald_pending_ns", "source_event_id")


def current(conn, query_intent="CURRENT"):
    """§2.6.1 retrieval visibility."""
    if query_intent == "CURRENT":
        sql = "SELECT * FROM beliefs WHERE state = 'ACTIVE' ORDER BY proposition_hash"
    else:
        sql = ("SELECT * FROM beliefs WHERE state IN"
               " ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED')"
               " ORDER BY proposition_hash, tx_from DESC")
    return conn.execute(sql).fetchall()


def by_proposition(conn, proposition_hash):
    """Resurrection path: a CURRENT query naming a proposition sees SUPERSEDED rows too."""
    return conn.execute(
        "SELECT * FROM beliefs WHERE proposition_hash=? ORDER BY tx_from",
        (proposition_hash,)).fetchall()


def as_of(conn, tx):
    """Read model AT a past transaction, rebuilt from the audit log.

    Returns a dict keyed by belief_id holding the newest audited version with
    `tx <= tx_boundary`. This is the query that makes the split model worth having: it is
    exact, and it costs one index range scan.
    """
    rows = conn.execute(
        "SELECT * FROM belief_audit WHERE tx <= ? ORDER BY tx, belief_id", (tx,))
    latest = {}
    for r in rows:
        latest[r["belief_id"]] = {f: r[f] for f in AUDIT_FIELDS}
    return latest


def verify_projection(conn):
    """Is `beliefs` exactly the latest audit row of every belief? Returns (ok, diffs).

    This is the parity check between write model and read model. It is cheap (one scan of
    `beliefs`, one grouped scan of `belief_audit`) and it is the thing a gate should run
    rather than trusting that both writers did their job.
    """
    projected = {}
    for r in conn.execute("SELECT * FROM beliefs"):
        projected[r["id"]] = {f: r[f] for f in AUDIT_FIELDS}
    latest = {}
    for r in conn.execute(
            "SELECT * FROM belief_audit ORDER BY tx"):
        latest[r["belief_id"]] = {f: r[f] for f in AUDIT_FIELDS}

    diffs = []
    for bid in sorted(set(projected) | set(latest)):
        p, a = projected.get(bid), latest.get(bid)
        if p is None or a is None:
            diffs.append((bid, "missing", p, a))
            continue
        changed = {f: (p[f], a[f]) for f in AUDIT_FIELDS if p[f] != a[f]}
        if changed:
            diffs.append((bid, changed, None, None))
    return (not diffs), diffs


def canonical(rows):
    """Byte-level canonical form of a belief set, for differential comparison."""
    import struct
    out = []
    for r in sorted(rows, key=lambda x: (x["proposition_hash"], x["tx_from"])):
        out.append(b"|".join([
            bytes(r["proposition_hash"]),
            r["state"].encode(),
            struct.pack(">d", r["confidence"]),
            struct.pack(">q", r["valid_from"]),
            struct.pack(">q", -1 if r["valid_to"] is None else r["valid_to"]),
            struct.pack(">q", r["tx_from"]),
            struct.pack(">q", -1 if r["tx_to"] is None else r["tx_to"]),
            struct.pack(">d", r["decay_rate"]),
            struct.pack(">q", -1 if r["bald_pending_ns"] is None else r["bald_pending_ns"]),
            struct.pack(">q", -1 if r["source_event_id"] is None else r["source_event_id"]),
        ]))
    return b"\n".join(out)
