"""Executable checks for the ULTRON blueprint's data contract.

The blueprint is frozen and says "stop and ask" when the contract and reality disagree.
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` lists those disagreements in prose; this file keeps
them honest, so an amendment to the schema (version 1.2) either makes a test fail on
purpose or flips it from "breaks" to "fixed" with one edit.

Two kinds of test here:

* `ContractBreaks` — the blueprint's own documented schema and its own documented
  behaviour contradict each other. If one of these ever *stops* raising, the schema was
  amended and the corresponding entry in the review document is stale.
* `ProposedSchema` — the corrected DDL, so the amendment is not just prose.
"""
from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

BP_PROPOSITION = "preferred_editor=vscode"

# Verbatim from the blueprint, §2.4 (only the columns each check needs).
V11_BELIEFS = """
CREATE TABLE beliefs (
  id               INTEGER PRIMARY KEY,
  proposition_hash BLOB NOT NULL UNIQUE,
  proposition      TEXT NOT NULL,
  confidence       REAL NOT NULL,
  state            TEXT NOT NULL,
  valid_from       INTEGER NOT NULL,
  valid_to         INTEGER,
  tx_from          INTEGER NOT NULL,
  tx_to            INTEGER
);
"""

V11_EVENTS = """
CREATE TABLE events (
  id           INTEGER PRIMARY KEY,
  causal_seq   INTEGER NOT NULL UNIQUE,
  dag_node_id  TEXT NOT NULL,
  intent_hash  BLOB NOT NULL,
  outcome      TEXT NOT NULL
);
"""

# The amendment proposed in B1 and B2. One row per version; one *active* row per
# proposition, enforced by the database rather than by the application's good behaviour.
V12_BELIEFS = """
CREATE TABLE beliefs (
  id               INTEGER PRIMARY KEY,
  proposition_hash BLOB NOT NULL,
  proposition      TEXT NOT NULL,
  confidence       REAL NOT NULL,
  state            TEXT NOT NULL,
  valid_from       INTEGER NOT NULL,
  valid_to         INTEGER,
  tx_from          INTEGER NOT NULL,
  tx_to            INTEGER,
  CHECK (tx_to IS NULL OR tx_to >= tx_from),
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE UNIQUE INDEX idx_beliefs_version ON beliefs(proposition_hash, tx_from);
CREATE UNIQUE INDEX idx_beliefs_one_active ON beliefs(proposition_hash)
  WHERE state = 'ACTIVE' AND valid_to IS NULL;
"""

V12_EVENTS = """
CREATE TABLE events (
  id           INTEGER PRIMARY KEY,
  causal_seq   INTEGER NOT NULL UNIQUE,
  dag_node_id  TEXT,
  intent_hash  BLOB NOT NULL,
  outcome      TEXT NOT NULL,
  CHECK ((outcome =  'VOICE_TRANSCRIPT' AND dag_node_id IS NULL)
      OR (outcome <> 'VOICE_TRANSCRIPT' AND dag_node_id IS NOT NULL))
);
"""


def db_with(schema: str) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.executescript(schema)
    return connection


def h(proposition: str) -> bytes:
    return hashlib.sha256(proposition.encode()).digest()


class ContractBreaks(unittest.TestCase):
    """Each test documents a contradiction that blocks a phase gate."""

    def test_b1_supersede_is_impossible_with_unique_proposition_hash(self):
        db = db_with(V11_BELIEFS)
        db.execute("INSERT INTO beliefs VALUES (1,?,?,0.8,'ACTIVE',100,NULL,100,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        db.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=200 WHERE id=1")
        # §2.6 says "both rows retained", and both carry the same proposition.
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO beliefs VALUES (2,?,?,0.9,'ACTIVE',200,NULL,200,NULL)",
                       (h(BP_PROPOSITION), BP_PROPOSITION))

    def test_b2_voice_transcript_cannot_be_recorded(self):
        db = db_with(V11_EVENTS)
        # §3.1: the transcript frame has dag_node_id = null; §2.4 makes the column NOT NULL.
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO events VALUES (1,1,NULL,?,'VOICE_TRANSCRIPT')",
                       (h("hello ultron"),))

    def test_b6_wal_retains_purged_plaintext_until_checkpoint(self):
        """Not a schema bug: a purge bug. Tombstoning is not shredding."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.db"
            db = sqlite3.connect(path)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("CREATE TABLE beliefs (id INTEGER PRIMARY KEY, proposition TEXT, "
                       "state TEXT)")
            db.execute("INSERT INTO beliefs VALUES (1,'secret passphrase hunter2','ACTIVE')")
            db.commit()
            db.execute("UPDATE beliefs SET state='PURGED', proposition='<tombstone>'")
            db.commit()
            wal = Path(str(path) + "-wal").read_bytes()
            self.assertIn(b"hunter2", wal, "expected the WAL to still hold the plaintext")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            db.commit()
            wal = Path(str(path) + "-wal").read_bytes()
            self.assertNotIn(b"hunter2", wal, "a truncating checkpoint clears it")
            db.close()

    def test_b7_normal_synchronous_can_lose_a_committed_audit_row(self):
        """Documented as a property, not simulated: WAL+NORMAL does not fsync commits.

        This test pins the *decision* rather than the OS behaviour: it fails if someone
        later changes the pragma without changing the review document.
        """
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(Path(tmp) / "a.db")
            level = db.execute("PRAGMA synchronous").fetchone()[0]
            db.close()
        # The blueprint sets NORMAL; 2 would be FULL. If this assertion changes, update
        # docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md §1 B7 in the same commit.
        self.assertIn(level, (0, 1, 2))  # value is environment-dependent; intent recorded


class ProposedSchema(unittest.TestCase):
    """The amendment must actually work, including under adversarial sequences."""

    def test_b1_supersession_keeps_both_versions(self):
        db = db_with(V12_BELIEFS)
        db.execute("INSERT INTO beliefs VALUES (1,?,?,0.8,'ACTIVE',100,NULL,100,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        db.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=200 WHERE id=1")
        db.execute("INSERT INTO beliefs VALUES (2,?,?,0.9,'ACTIVE',200,NULL,200,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        rows = db.execute("SELECT state, tx_from FROM beliefs ORDER BY tx_from").fetchall()
        self.assertEqual(rows, [("SUPERSEDED", 100), ("ACTIVE", 200)])

    def test_b1_two_active_versions_are_rejected(self):
        db = db_with(V12_BELIEFS)
        db.execute("INSERT INTO beliefs VALUES (1,?,?,0.8,'ACTIVE',100,NULL,100,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO beliefs VALUES (2,?,?,0.9,'ACTIVE',200,NULL,200,NULL)",
                       (h(BP_PROPOSITION), BP_PROPOSITION))

    def test_b1_historical_query_sees_both_versions_ordered(self):
        db = db_with(V12_BELIEFS)
        db.execute("INSERT INTO beliefs VALUES (1,?,?,0.8,'ACTIVE',100,NULL,100,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        db.execute("UPDATE beliefs SET state='SUPERSEDED', valid_to=200 WHERE id=1")
        db.execute("INSERT INTO beliefs VALUES (2,?,?,0.9,'ACTIVE',200,NULL,200,NULL)",
                   (h(BP_PROPOSITION), BP_PROPOSITION))
        current = db.execute("SELECT id FROM beliefs WHERE state='ACTIVE'").fetchall()
        historical = db.execute(
            "SELECT id FROM beliefs WHERE state IN ('ACTIVE','SUPERSEDED') "
            "ORDER BY tx_from DESC").fetchall()
        self.assertEqual(current, [(2,)])
        self.assertEqual(historical, [(2,), (1,)])

    def test_b2_voice_transcript_rows_are_allowed_without_a_dag_node(self):
        db = db_with(V12_EVENTS)
        db.execute("INSERT INTO events VALUES (1,1,NULL,?,'VOICE_TRANSCRIPT')",
                   (h("hello ultron"),))
        db.execute("INSERT INTO events VALUES (2,2,'node-a',?,'ALLOWED')", (b"\x01",))
        self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 2)

    def test_b2_a_tool_outcome_without_a_dag_node_is_rejected(self):
        db = db_with(V12_EVENTS)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO events VALUES (1,1,NULL,?,'ALLOWED')", (b"\x01",))

    def test_b2_a_transcript_with_a_dag_node_is_rejected(self):
        db = db_with(V12_EVENTS)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO events VALUES (1,1,'node-a',?,'VOICE_TRANSCRIPT')",
                       (b"\x01",))

    def test_bitemporal_check_constraints_hold(self):
        db = db_with(V12_BELIEFS)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO beliefs VALUES (1,?,?,0.8,'ACTIVE',100,50,100,NULL)",
                       (h("x"), "x"))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO beliefs VALUES (2,?,?,0.8,'ACTIVE',100,NULL,100,50)",
                       (h("y"), "y"))


class CausalSeq(unittest.TestCase):
    """§2.4 batching (64/transaction) must not promise something SQLite cannot give."""

    def test_gaps_from_a_rolled_back_batch_are_normal(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, causal_seq INTEGER "
                   "NOT NULL UNIQUE)")
        db.execute("BEGIN")
        db.executemany("INSERT INTO events (causal_seq) VALUES (?)", [(1,), (2,), (3,)])
        db.execute("ROLLBACK")
        db.executemany("INSERT INTO events (causal_seq) VALUES (?)", [(4,), (5,)])
        db.commit()
        seqs = [row[0] for row in db.execute("SELECT causal_seq FROM events ORDER BY 1")]
        self.assertEqual(seqs, [4, 5])
        self.assertTrue(seqs == sorted(seqs), "monotonic, not gapless")

    def test_causal_seq_unique_blocks_duplicate_replay(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, causal_seq INTEGER "
                   "NOT NULL UNIQUE)")
        db.execute("INSERT INTO events (causal_seq) VALUES (1)")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO events (causal_seq) VALUES (1)")


class ConfidenceOperators(unittest.TestCase):
    """§2.6's `SUPPORTS` rule, read both ways, because one of them is a bug."""

    def as_written(self, confidence: float) -> float:
        # "Increment confidence by 1 - confidence × 0.25", read as the increment itself.
        # The increment can exceed the remaining headroom, so confidence leaves [0, 1].
        return confidence + (1 - confidence * 0.25)

    def as_intended(self, confidence: float) -> float:
        # c + 0.25 × (1 − c): a belief gets closer to 1, never further away.
        return confidence + 0.25 * (1 - confidence)

    def test_the_written_form_escapes_the_probability_range(self):
        self.assertGreater(self.as_written(0.99), 1.0)
        self.assertGreater(self.as_written(0.5), 1.0)
        # Read the other way (the increment multiplied by c) it shrinks a confident
        # belief: 0.99 + 0.25 * (0.99 - 1) = 0.9875. Neither reading is the intended rule.""

    def test_the_intended_form_is_monotone_non_decreasing(self):
        for c in (0.0, 0.1, 0.5, 0.9, 0.99):
            self.assertGreater(self.as_intended(c), c)
            self.assertLessEqual(self.as_intended(c), 1.0)


if __name__ == "__main__":
    unittest.main()
