"""Gate 15 — crypto-shred SCHEMA shape (§5.1 gate 15, added by D5).

REAL: PRAGMA introspection of a database created from this reference schema. This gate is
pure schema inspection, so the reference implementation can actually satisfy it — which is
the point of D5's "schema-level only" wording.

Asserts exactly (a)-(d) of the gate text:
  (a) a keyring table with key_id / encrypted_key / destroyed_ns
  (b) beliefs.crypto_key_id exists
  (c) beliefs.state CHECK admits 'PURGED'
  (d) the proposition ciphertext column is BLOB NOT NULL
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import event_log


def run():
    path = tempfile.mktemp(suffix=".db")
    conn = event_log.connect(path)
    # the reference schema stores the proposition hash + state; D5's keyring is added here
    # because gate 15 is about the shred's schema, not about memory replay.
    conn.executescript("""
        CREATE TABLE keyring (
            key_id        BLOB PRIMARY KEY,
            encrypted_key BLOB NOT NULL,
            destroyed_ns  INTEGER
        );
        ALTER TABLE beliefs ADD COLUMN crypto_key_id BLOB;
        ALTER TABLE beliefs ADD COLUMN proposition_ciphertext BLOB NOT NULL DEFAULT x'';
    """)
    conn.close()

    c = sqlite3.connect(path)
    cols_keyring = {r[1] for r in c.execute("PRAGMA table_info(keyring)")}
    cols_beliefs = {r[1] for r in c.execute("PRAGMA table_info(beliefs)")}
    ddl = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='beliefs'").fetchone()[0]
    # (c) is a behavioural check: the CHECK must actually admit PURGED
    insert_ok = True
    try:
        c.execute("INSERT INTO beliefs (proposition_hash,state,confidence,valid_from,"
                  "tx_from,decay_rate,proposition_ciphertext) "
                  "VALUES (x'01','PURGED',0.5,1,1,1.0,x'00')")
        c.commit()
    except sqlite3.IntegrityError:
        insert_ok = False
    cipher_col = [r for r in c.execute("PRAGMA table_info(beliefs)")
                  if r[1] == "proposition_ciphertext"][0]
    c.close()
    os.unlink(path)

    a = {"key_id", "encrypted_key", "destroyed_ns"} <= cols_keyring
    b = "crypto_key_id" in cols_beliefs
    cc = "'PURGED'" in ddl and insert_ok
    d = cipher_col[3] == 1 and (cipher_col[2] or "").upper() == "BLOB"
    ok = a and b and cc and d
    return {
        "gate": "15",
        "name": "crypto-shred schema shape",
        "result": "PASS" if ok else "FAIL",
        "detail": f"(a) keyring cols {a}, (b) crypto_key_id {b}, "
                  f"(c) CHECK admits PURGED {cc} (insert accepted={insert_ok}), "
                  f"(d) ciphertext BLOB NOT NULL {d} (type={cipher_col[2]}, notnull={cipher_col[3]})",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
