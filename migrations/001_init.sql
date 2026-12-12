-- DRAFT - transcribed from §2.4 (post B1/B2/B6/B7/P10), pending human review
--
-- Transcribed from docs/BLUEPRINT.v1.2.proposed.md §2.4. NOT [VERIFIED]: not yet run
-- against a real database by the repository's test suite (tests/test_blueprint_contracts.py
-- exercises equivalent DDL in memory, but not this file).
--
-- Deliberate deviations from a literal transcription, each marked below:
--   1. `beliefs.proposition_ciphertext` is BLOB NOT NULL, so `beliefs` cannot be
--      populated before an encryption key exists. That makes the memory worker's own
--      first boot depend on libsecret. v1.2 chose "always encrypted" over "may carry a
--      key"; the consequence is recorded as an open item, not silently softened here.
--   2. PRAGMAs are NOT set in this file. `synchronous`, `secure_delete` and
--      `journal_mode` are connection-level and must be set by the memory worker on every
--      connection (see the `-- connection pragmas` block at the bottom, commented out).

PRAGMA foreign_keys = ON;

CREATE TABLE events (
  id              INTEGER PRIMARY KEY,
  -- strictly monotonic, gaps permitted (v1.2 P10): a rolled-back batch of up to 64
  -- events leaves a gap, which is correct and must not be "fixed" by reusing numbers.
  causal_seq      INTEGER NOT NULL UNIQUE,
  -- nullable: a voice transcript has no DAG node yet (v1.2 B2, §3.1).
  dag_node_id     TEXT,
  intent_hash     BLOB NOT NULL,
  proof_hash      BLOB NOT NULL,
  effect_pre_hash BLOB,
  effect_post_hash BLOB,
  outcome         TEXT NOT NULL,
  timestamp_ns    INTEGER NOT NULL,
  provenance      TEXT NOT NULL,
  CHECK ( (outcome =  'VOICE_TRANSCRIPT' AND dag_node_id IS NULL)
       OR (outcome <> 'VOICE_TRANSCRIPT' AND dag_node_id IS NOT NULL) ),
  CHECK (causal_seq > 0),
  CHECK (timestamp_ns > 0),
  CHECK (outcome IN ('ALLOWED','DENIED_POLICY','DENIED_PROOF','DENIED_EFFECT_MISMATCH',
                     'DENIED_LEASE_STALE','FAILED_WORKER','FAILED_TIMEOUT','VOICE_TRANSCRIPT')),
  CHECK (provenance IN ('USER_TYPED','APP_RENDERED','REMOTE_CONTENT',
                        'SYSTEM_NOTIFICATION','EPISTEMIC_INVESTIGATION'))
);
CREATE INDEX idx_events_dag ON events(dag_node_id);
CREATE INDEX idx_events_seq ON events(causal_seq);

CREATE TABLE beliefs (
  id                     INTEGER PRIMARY KEY,
  proposition_hash       BLOB NOT NULL,          -- NOT UNIQUE (v1.2 B1)
  proposition_ciphertext BLOB NOT NULL,          -- always encrypted (v1.2 B6)
  confidence             REAL NOT NULL,
  precision              REAL NOT NULL,
  decay_rate             REAL NOT NULL DEFAULT 1.0,
  state                  TEXT NOT NULL,
  valid_from             INTEGER NOT NULL,
  valid_to               INTEGER,
  tx_from                INTEGER NOT NULL,
  tx_to                  INTEGER,
  efe_current            REAL,
  bald_pending           REAL,
  source_event_id        INTEGER REFERENCES events(id),
  -- Phase 3 note: §2.6.3 step 3 "sets crypto_key_id = NULL", which NOT NULL forbids.
  -- Rather than drop the constraint (it is what makes a keyless write impossible, the
  -- property §2.6.2's boot order relies on), a shredded row carries the 16-byte all-zero
  -- sentinel. "Key already gone" is `crypto_key_id = zeroblob(16)`, not `IS NULL`.
  -- A zero blob is safe: keyring.key_id is a SHA-256, and no SHA-256 is all zeros.
  crypto_key_id          BLOB NOT NULL,
  CHECK (state IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED','PURGED')),
  CHECK (confidence >= 0.0 AND confidence <= 1.0),
  CHECK (precision >= 0.0),
  CHECK (decay_rate >= 1.0),
  CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CHECK (tx_to    IS NULL OR tx_to    >= tx_from)
);
CREATE INDEX idx_beliefs_state ON beliefs(state, valid_from, valid_to);
CREATE INDEX idx_beliefs_prop  ON beliefs(proposition_hash);
-- one row per (proposition, system-time version): both supersession rows are retained
CREATE UNIQUE INDEX uq_beliefs_prop_tx ON beliefs(proposition_hash, tx_from);
-- at most one ACTIVE version per proposition: makes "the current belief" well-defined
CREATE UNIQUE INDEX uq_beliefs_one_active
  ON beliefs(proposition_hash) WHERE state = 'ACTIVE';

CREATE TABLE causal_edges (
  id             INTEGER PRIMARY KEY,
  from_event_id  INTEGER NOT NULL REFERENCES events(id),
  to_belief_id   INTEGER NOT NULL REFERENCES beliefs(id),
  edge_type      TEXT NOT NULL,
  provenance_tag TEXT NOT NULL,
  tx_from        INTEGER NOT NULL,
  tx_to          INTEGER,
  CHECK (edge_type IN ('CAUSES','SUPERSEDES','CONTRADICTS','SUPPORTS')),
  CHECK (tx_to IS NULL OR tx_to >= tx_from)
);
CREATE INDEX idx_edges_from ON causal_edges(from_event_id);
CREATE INDEX idx_edges_to   ON causal_edges(to_belief_id);

CREATE TABLE write_queue (
  seq          INTEGER PRIMARY KEY AUTOINCREMENT,
  payload      BLOB NOT NULL,
  enqueued_ns  INTEGER NOT NULL,
  processed_ns INTEGER,
  CHECK (processed_ns IS NULL OR processed_ns >= enqueued_ns)
);

CREATE TABLE keyring (
  key_id        BLOB PRIMARY KEY,      -- SHA-256 of the key
  encrypted_key BLOB NOT NULL,         -- wrapped by the OS keyring master
  created_ns    INTEGER NOT NULL,
  destroyed_ns  INTEGER,               -- non-NULL = shredded
  CHECK (destroyed_ns IS NULL OR destroyed_ns >= created_ns)
);

-- connection pragmas (v1.2 B7/B6) — set on EVERY connection by ultron_workers.memory:
--   PRAGMA journal_mode  = WAL;
--   PRAGMA synchronous   = FULL;
--   PRAGMA foreign_keys  = ON;
--   PRAGMA busy_timeout  = 5000;
--   PRAGMA secure_delete = ON;
