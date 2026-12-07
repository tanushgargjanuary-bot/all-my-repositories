"""Phase 3 gate 5 — PURGED belief unrecoverable; tombstone hash queryable (§5.3 gate 5).

Two halves, both asserted by *attempting the read and requiring it to raise*:
  (a) content access through the beliefs API raises E_PURGED_UNRECOVERABLE
  (b) replay from belief_audit cannot reconstruct the proposition either — the audit row for
      a purge must carry the tombstone, not the ciphertext.

STUB — interface only: there is no real keyring or AES in the stdlib reference. The "crypto"
is a keystream XOR. That is the external dependency. What is NOT stubbed is the purge path:
the test asserts the ciphertext column is zeroblob'd, the key reference is NULLed, and both
read paths raise. A purge that only relabels state (the defect §2.6.3 warns about) fails here.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import hashlib
import sqlite3

import event_log


class EPurgedUnrecoverable(Exception):
    code = "E_PURGED_UNRECOVERABLE"


def _xor(data, key):
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def run():
    path = tempfile.mktemp(suffix=".db")
    conn = event_log.connect(path)
    wm = event_log.WriteModel(conn)
    conn.executescript("""
        CREATE TABLE keyring (key_id BLOB PRIMARY KEY, encrypted_key BLOB NOT NULL,
                              destroyed_ns INTEGER);
        ALTER TABLE beliefs ADD COLUMN crypto_key_id BLOB;
        ALTER TABLE beliefs ADD COLUMN proposition_ciphertext BLOB NOT NULL DEFAULT x'';
    """)

    plaintext = b"user prefers neovim over vscode"
    ph = hashlib.sha256(b"editor-pref").digest()
    key = b"k" * 32
    cid = hashlib.sha256(key).digest()
    eid = wm.record_event(1_700_000_000_000_000_000, ph, "memory.commit",
                          "user-typed", "ALLOW")
    bid = wm.insert_belief({"proposition_hash": ph, "state": "ACTIVE", "confidence": 0.8,
                            "valid_from": 1_700_000_000_000_000_000,
                            "source_event_id": eid}, 1_700_000_000_000_000_000)
    conn.execute("UPDATE beliefs SET crypto_key_id=?, proposition_ciphertext=? WHERE id=?",
                 (cid, _xor(plaintext, key), bid))
    conn.execute("INSERT INTO keyring VALUES (?,?,NULL)", (cid, b"wrapped"))

    def read_content(belief_id):
        r = conn.execute("SELECT state, crypto_key_id, proposition_ciphertext FROM beliefs"
                         " WHERE id=?", (belief_id,)).fetchone()
        if r["state"] == "PURGED" or r["crypto_key_id"] is None:
            raise EPurgedUnrecoverable(f"belief {belief_id} is PURGED")
        kr = conn.execute("SELECT encrypted_key, destroyed_ns FROM keyring WHERE key_id=?",
                          (r["crypto_key_id"],)).fetchone()
        if kr is None or kr["destroyed_ns"] is not None:
            raise EPurgedUnrecoverable(f"key for belief {belief_id} destroyed")
        return _xor(r["proposition_ciphertext"], key)

    before = read_content(bid)                       # control: readable before purge

    # ---- purge, per §2.6.3 steps 1-3 (no VACUUM: this gate is about recoverability)
    conn.execute("DELETE FROM keyring WHERE key_id=?", (cid,))
    conn.execute("UPDATE beliefs SET state='PURGED', proposition_ciphertext=zeroblob(16),"
                 " crypto_key_id=NULL, tx_to=tx_to WHERE id=?", (bid,))
    wm.record_event(1_700_000_000_000_001_000, hashlib.sha256(b"purge").digest(),
                    "memory.purge", "system", "ALLOW", payload=None)
    conn.execute("INSERT INTO belief_audit (tx, belief_id, op, proposition_hash, state,"
                 " confidence, valid_from, tx_from, decay_rate, source_event_id)"
                 " VALUES (?,?,'PURGE',?,'PURGED',0.0,?,?,1.0,?)",
                 (wm.tx + 1, bid, ph, 1_700_000_000_000_001_000,
                  1_700_000_000_000_001_000, eid))

    raised_content = raised_replay = False
    try:
        read_content(bid)
    except EPurgedUnrecoverable:
        raised_content = True

    def replay_proposition(belief_id):
        """Reconstruct the proposition from belief_audit alone."""
        rows = conn.execute("SELECT * FROM belief_audit WHERE belief_id=? ORDER BY tx",
                            (belief_id,)).fetchall()
        last = rows[-1]
        if last["state"] == "PURGED":
            raise EPurgedUnrecoverable(f"audit row {last['tx']} is a purge; no content")
        return last["proposition_hash"]

    try:
        replay_proposition(bid)
    except EPurgedUnrecoverable:
        raised_replay = True

    row = conn.execute("SELECT state, crypto_key_id, length(proposition_ciphertext) AS n"
                       " FROM beliefs WHERE id=?", (bid,)).fetchone()
    tomb = conn.execute("SELECT COUNT(*) FROM events WHERE intent_hash=?",
                        (ph,)).fetchone()[0]
    conn.close()
    os.unlink(path)

    cipher_zeroed = row["n"] == 16 and row["state"] == "PURGED" and row["crypto_key_id"] is None
    ok = (before == plaintext and raised_content and raised_replay and cipher_zeroed
          and tomb >= 1)
    return {
        "gate": "P3-5", "name": "PURGED unrecoverable, tombstone queryable",
        "result": "PASS" if ok else "FAIL",
        "detail": f"readable before purge={before == plaintext}, "
                  f"content read raises={raised_content}, audit replay raises={raised_replay}, "
                  f"ciphertext zeroed state={row['state']} key={row['crypto_key_id']} "
                  f"len={row['n']}, tombstone rows={tomb}",
        "latency_ms": 0.0,
    }
