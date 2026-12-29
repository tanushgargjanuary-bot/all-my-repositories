"""P10 — append-only write model for ULTRON's memory.

SPLIT MODEL (this file is the write half)
    belief_audit : append-only, one row per mutation. The history.
    events       : append-only, one row per intent. The cause.
    beliefs      : read model, projected from belief_audit. See beliefs_table.py.

The invariant this module exists to hold: *every* mutation inserts exactly one
belief_audit row **in the same transaction**. A mutation that touches `beliefs`
without appending to `belief_audit` is a bug that no test in this package can see
later — the history would silently stop matching the projection. `assert_parity()`
in reconcile.py is the detector.

Timestamps are INTEGER nanoseconds everywhere (see FINDINGS_v2.md §2: `bald_pending
REAL` loses 21 ns above 2^53; this model does not repeat that).
"""
import hashlib
import json
import sqlite3

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;          -- durability matters: gates kill this process
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY,
    causal_seq      INTEGER NOT NULL UNIQUE,
    ts_ns           INTEGER NOT NULL,
    intent_hash     BLOB NOT NULL,
    tool_name       TEXT NOT NULL,
    provenance      TEXT NOT NULL,
    decision        TEXT NOT NULL,          -- ALLOW / DENY / FAILED
    denial_reason   TEXT,
    payload         BLOB
);

CREATE TABLE IF NOT EXISTS beliefs (
    id                    INTEGER PRIMARY KEY,
    proposition_hash      BLOB NOT NULL,
    state                 TEXT NOT NULL,
    confidence            REAL NOT NULL,
    valid_from            INTEGER NOT NULL,
    valid_to              INTEGER,
    tx_from               INTEGER NOT NULL,
    tx_to                 INTEGER,
    decay_rate            REAL NOT NULL DEFAULT 1.0,
    bald_pending_ns       INTEGER,           -- INTEGER, not REAL: see §4 of P1 FINDINGS
    source_event_id       INTEGER REFERENCES events(id),
    CHECK (state IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED','PURGED')),
    CHECK (confidence >= 0.0 AND confidence <= 1.0),
    CHECK (decay_rate >= 1.0),
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CHECK (tx_to   IS NULL OR tx_to   >= tx_from)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_beliefs_prop_tx
    ON beliefs(proposition_hash, tx_from);
CREATE UNIQUE INDEX IF NOT EXISTS uq_beliefs_one_active
    ON beliefs(proposition_hash) WHERE state = 'ACTIVE';

CREATE TABLE IF NOT EXISTS belief_audit (
    tx                INTEGER NOT NULL,      -- commit sequence; == events.causal_seq
    belief_id         INTEGER NOT NULL,
    op                TEXT NOT NULL,         -- INSERT / UPDATE / RETIRE
    proposition_hash  BLOB NOT NULL,
    state             TEXT NOT NULL,
    confidence        REAL NOT NULL,
    valid_from        INTEGER NOT NULL,
    valid_to          INTEGER,
    tx_from           INTEGER NOT NULL,
    tx_to             INTEGER,
    decay_rate        REAL NOT NULL,
    bald_pending_ns   INTEGER,
    source_event_id   INTEGER,
    PRIMARY KEY (tx, belief_id)
);
CREATE INDEX IF NOT EXISTS ix_audit_tx ON belief_audit(tx);
CREATE INDEX IF NOT EXISTS ix_audit_belief ON belief_audit(belief_id);

-- The commit marker. A process that dies mid-transaction leaves no row here, which is
-- how reconcile.py tells "crashed before commit" from "committed but not projected".
CREATE TABLE IF NOT EXISTS commit_log (
    tx         INTEGER PRIMARY KEY,
    ts_ns      INTEGER NOT NULL,
    n_rows     INTEGER NOT NULL,      -- audit rows written in this transaction
    digest     BLOB NOT NULL          -- sha256 of those rows, canonical order
);
"""

def _norm(b):
    """Fill the nullable fields so a caller may pass a partial belief dict.

    Defaulting here (not at each call site) is deliberate: three call sites previously each
    had to remember `valid_to=None`, and one of them did not.
    """
    d = dict(b)
    d.setdefault("valid_to", None)
    d.setdefault("tx_to", None)
    d.setdefault("decay_rate", 1.0)
    d.setdefault("bald_pending_ns", None)
    d.setdefault("state", "ACTIVE")
    return d


AUDIT_COLS = ("belief_id", "op", "proposition_hash", "state", "confidence",
              "valid_from", "valid_to", "tx_from", "tx_to", "decay_rate",
              "bald_pending_ns", "source_event_id")


def connect(path=":memory:", create=True):
    conn = sqlite3.connect(path, isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    if create:
        conn.executescript(SCHEMA)
    return conn


def _rows_digest(rows):
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps([r[c] if not isinstance(r[c], bytes) else r[c].hex()
                             for c in ("belief_id",) + AUDIT_COLS[1:]],
                            separators=(",", ":")).encode())
    return h.digest()


class WriteModel:
    """The append-only writer. One public method per mutation; all of them commit
    audit + projection + commit_log together or not at all."""

    def __init__(self, conn):
        self.conn = conn
        self.tx = 0

    # ---------------------------------------------------------------- helpers
    def _next_tx(self):
        """The tx counter is shared by events and beliefs, so it must be derived from the
        single place both write: commit_log. Deriving it from belief_audit alone reuses a tx
        number after any event-only commit — measured as a UNIQUE commit_log.tx failure."""
        row = self.conn.execute(
            "SELECT COALESCE(MAX(tx), 0) + 1 FROM commit_log").fetchone()
        return row[0]

    def _append_audit(self, tx, belief_id, op, b):
        self.conn.execute(
            "INSERT INTO belief_audit (tx, belief_id, op, proposition_hash, state, confidence,"
            " valid_from, valid_to, tx_from, tx_to, decay_rate, bald_pending_ns, source_event_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (tx, belief_id, op, b["proposition_hash"], b["state"], b["confidence"],
             b["valid_from"], b["valid_to"], b["tx_from"], b["tx_to"],
             b["decay_rate"], b["bald_pending_ns"], b["source_event_id"]))

    def _project(self, belief_id, b):
        """Apply the same state to the read model. Called ONLY from inside the same
        transaction as the audit append."""
        self.conn.execute(
            "UPDATE beliefs SET proposition_hash=?, state=?, confidence=?, valid_from=?,"
            " valid_to=?, tx_from=?, tx_to=?, decay_rate=?, bald_pending_ns=?,"
            " source_event_id=? WHERE id=?",
            (b["proposition_hash"], b["state"], b["confidence"], b["valid_from"],
             b["valid_to"], b["tx_from"], b["tx_to"], b["decay_rate"],
             b["bald_pending_ns"], b["source_event_id"], belief_id))

    def _commit(self, tx, n_rows, ts_ns):
        rows = self.conn.execute(
            "SELECT * FROM belief_audit WHERE tx=? ORDER BY belief_id", (tx,)).fetchall()
        self.conn.execute(
            "INSERT INTO commit_log (tx, ts_ns, n_rows, digest) VALUES (?,?,?,?)",
            (tx, ts_ns, n_rows, _rows_digest(rows)))
        self.conn.execute("COMMIT")
        self.tx = tx

    def _begin(self):
        self.conn.execute("BEGIN IMMEDIATE")

    def _rollback(self):
        try:
            self.conn.execute("ROLLBACK")
        except sqlite3.OperationalError:
            pass

    # -------------------------------------------------------------- mutations
    def record_event(self, ts_ns, intent_hash, tool_name, provenance, decision,
                     denial_reason=None, payload=None):
        """Append an intent's outcome. This is the event log proper."""
        self._begin()
        try:
            seq = self.conn.execute(
                "SELECT COALESCE(MAX(causal_seq), 0) + 1 FROM events").fetchone()[0]
            cur = self.conn.execute(
                "INSERT INTO events (causal_seq, ts_ns, intent_hash, tool_name, provenance,"
                " decision, denial_reason, payload) VALUES (?,?,?,?,?,?,?,?)",
                (seq, ts_ns, intent_hash, tool_name, provenance, decision,
                 denial_reason, payload))
            eid = cur.lastrowid
            tx = self._next_tx()
            self.conn.execute("INSERT INTO commit_log (tx, ts_ns, n_rows, digest)"
                              " VALUES (?,?,?,?)", (tx, ts_ns, 0, b""))
            self.conn.execute("COMMIT")
            self.tx = tx
            return eid
        except BaseException:
            self._rollback()
            raise

    def insert_belief(self, b, ts_ns):
        """First version of a proposition."""
        self._begin()
        try:
            tx = self._next_tx()
            cur = self.conn.execute(
                "INSERT INTO beliefs (proposition_hash, state, confidence, valid_from,"
                " valid_to, tx_from, tx_to, decay_rate, bald_pending_ns, source_event_id)"
                " VALUES (?,?,?,?,NULL,?,NULL,?,?,?)",
                (b["proposition_hash"], b["state"], b["confidence"], b["valid_from"],
                 tx, b.get("decay_rate", 1.0), b.get("bald_pending_ns"), b["source_event_id"]))
            bid = cur.lastrowid
            row = _norm(dict(b, tx_from=tx))
            self._append_audit(tx, bid, "INSERT", row)
            self._commit(tx, 1, ts_ns)
            return bid
        except BaseException:
            self._rollback()
            raise

    def mutate_belief(self, belief_id, changes, ts_ns, op="UPDATE"):
        """Any in-place change. `changes` must be the FULL new row, not a patch, so the
        audit row is self-contained (a replay never has to walk backwards to reconstruct
        a value that the UPDATE destroyed)."""
        self._begin()
        try:
            tx = self._next_tx()
            changes = _norm(changes)
            self._project(belief_id, changes)
            self._append_audit(tx, belief_id, op, changes)
            self._commit(tx, 1, ts_ns)
            return tx
        except BaseException:
            self._rollback()
            raise

    def supersede(self, old_id, new_belief, ts_ns):
        """Retire the old row and insert the new one **atomically**. This is the case the
        prior P1 probe got wrong twice: a CAUSES that lands on an existing ACTIVE row also
        needs the retire, because uq_beliefs_one_active forbids two ACTIVE rows."""
        self._begin()
        try:
            tx = self._next_tx()
            old = dict(self.conn.execute(
                "SELECT * FROM beliefs WHERE id=?", (old_id,)).fetchone())
            old.update(state="SUPERSEDED", valid_to=new_belief["valid_from"], tx_to=tx,
                       decay_rate=old["decay_rate"] * 3.0)
            self._project(old_id, old)
            self._append_audit(tx, old_id, "RETIRE", old)

            cur = self.conn.execute(
                "INSERT INTO beliefs (proposition_hash, state, confidence, valid_from,"
                " valid_to, tx_from, tx_to, decay_rate, bald_pending_ns, source_event_id)"
                " VALUES (?,?,?,?,NULL,?,NULL,?,?,?)",
                (new_belief["proposition_hash"], "ACTIVE", new_belief["confidence"],
                 new_belief["valid_from"], tx, 1.0, None, new_belief["source_event_id"]))
            new_id = cur.lastrowid
            row = _norm(dict(new_belief, state="ACTIVE", tx_from=tx, decay_rate=1.0))
            self._append_audit(tx, new_id, "INSERT", row)
            self._commit(tx, 2, ts_ns)
            return new_id
        except BaseException:
            self._rollback()
            raise
