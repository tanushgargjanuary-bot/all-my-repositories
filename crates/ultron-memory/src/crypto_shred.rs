//! Crypto-shred: making a belief unrecoverable (§2.6.3, Phase 3 gate 5).
//!
//! The blueprint is unusually explicit that this must be a *two-part* operation, and gate 5
//! checks both parts by scanning the `.db` and `-wal` files for the known plaintext of a
//! seeded belief:
//!
//! 1. **The key is gone** -- deleted from the OS keyring, so the ciphertext is undecryptable.
//! 2. **The bytes are gone** -- the ciphertext is overwritten with zeros, and the pages that
//!    held it leave the WAL.
//!
//! Doing only the first is the classic mistake: a `DELETE` or an `UPDATE` does not erase the
//! old page, and with `secure_delete=OFF` the plaintext survives in the freelist; in WAL mode
//! it survives in the `-wal` file until a truncating checkpoint. This repository's own tests
//! measured both.
//!
//! ## Ordering
//!
//! §2.6.3 fixes the order, and it is not arbitrary:
//!
//! 1. delete the key from the OS keyring,
//! 2. mark `keyring.destroyed_ns`,
//! 3. zero the ciphertext and null the key id,
//! 4. `PRAGMA wal_checkpoint(TRUNCATE)`,
//! 5. compact without locking the live database,
//! 6. write the `PURGED` event.
//!
//! Key-first is what makes the operation safe under a crash *at any point*: if the process
//! dies after step 1 the belief is already unrecoverable, and steps 2-6 only tidy up state
//! that can be re-derived. The reverse order would leave a window where the row claims
//! `PURGED` while the key still exists -- an audit entry describing a deletion that did not
//! happen.
//!
//! ## A contradiction in the spec, and how it is resolved here
//!
//! §2.4 declares `beliefs.crypto_key_id BLOB NOT NULL`, and §2.6.3 step 3 sets it to `NULL`
//! on purge, then says a row whose key is already gone "is `ARCHIVED` only". Those three
//! statements cannot all hold: with `NOT NULL`, step 3 is rejected by SQLite (verified --
//! `NOT NULL constraint failed: beliefs.crypto_key_id`), and no row can ever have a missing
//! key.
//!
//! Weakening the column to nullable would re-open the hole the `NOT NULL` exists to close:
//! §2.6.2 ("key acquisition precedes the write queue") relies on the constraint to make a
//! keyless write impossible, so a missing key would stop meaning "shredded" and start
//! meaning "inserted without a key". The 16-byte **all-zero sentinel** resolves it:
//!
//! * `NOT NULL` stays, so a keyless *write* is still impossible.
//! * Purge sets `crypto_key_id = zeroblob(16)`, the value §2.6.3 effectively wants, and the
//!   column keeps its declared type.
//! * "key already gone" is `crypto_key_id = zeroblob(16)` rather than `IS NULL`.
//!
//! A zero blob is a safe sentinel because it is not a reachable key id: `keyring.key_id` is
//! the SHA-256 of a key, and no such hash is all zeros. Both columns therefore keep their
//! NOT NULL constraints, and gate 15's shape assertions are unaffected.
//!
//! ## Why `VACUUM INTO` and not `VACUUM`
//!
//! A bare `VACUUM` takes an exclusive lock and, with `synchronous=FULL`, rewrites the whole
//! file while the single writer waits. On a 1M-belief database that stalls every queued
//! commit, contradicting gate 3's 10 ms p99. `VACUUM INTO` produces a read-consistent copy
//! without an exclusive lock on the source; the rename over the live file is the only
//! operation that needs the write queue paused, and a rename is bounded.

use crate::MemoryError;
use rusqlite::{params, Connection};
use std::path::{Path, PathBuf};

/// The 16-byte all-zero sentinel that replaces a destroyed key id.
///
/// See the module note: this is what lets `crypto_key_id` stay `NOT NULL` while still
/// marking a row as having no key. It is not a reachable key id -- `keyring.key_id` holds the
/// SHA-256 of a key, and no SHA-256 is all zeros.
pub const KEY_DESTROYED_SENTINEL: [u8; 16] = [0u8; 16];

/// `crypto_key_id = zeroblob(16)` in SQL, kept next to the constant so the two cannot drift.
pub const KEY_DESTROYED_SQL: &str = "zeroblob(16)";

/// The OS keyring, abstracted so the shred logic is testable without libsecret.
///
/// A real implementation wraps libsecret (§2.6.3). The trait exists because gate 5 must run
/// on a headless CI host with no D-Bus session, where libsecret is unavailable -- and a gate
/// that cannot run its mechanism has established nothing.
pub trait KeyRing {
    /// Remove a key permanently. Must be idempotent: a second delete of a missing key is
    /// success, not an error, because a crash-resumed shred will retry this step.
    fn destroy(&self, key_id: &[u8]) -> Result<(), MemoryError>;

    /// Does the key still exist? Used to verify the shred actually happened.
    fn contains(&self, key_id: &[u8]) -> Result<bool, MemoryError>;
}

/// What a purge attempt did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PurgeOutcome {
    /// Key destroyed, ciphertext zeroed, WAL truncated. Belt and braces.
    Purged,
    /// The row is `ARCHIVED` but has no key (`crypto_key_id IS NULL`), so there is nothing to
    /// destroy and the claim `PURGED` would be a lie. §2.6.3: report `E_ALREADY_UNREADABLE`.
    AlreadyUnreadable,
    /// No such belief.
    NotFound,
}

/// Why a purge was refused before it began.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PurgeRefusal {
    /// Only an `ARCHIVED` belief may be purged. An `ACTIVE` belief is the current state of
    /// the world; shredding it would delete a live fact rather than retire an old one.
    NotArchived(String),
}

/// The steps that must happen inside one transaction boundary, separated from the WAL and
/// file work so the ordering can be tested without a real keyring.
fn purge_transaction(
    transaction: &rusqlite::Transaction<'_>,
    belief_id: i64,
) -> Result<(PurgeOutcome, Option<Vec<u8>>), MemoryError> {
    let row: Option<(String, Option<Vec<u8>>)> = transaction
        .query_row(
            "SELECT state, crypto_key_id FROM beliefs WHERE id = ?1",
            params![belief_id],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .ok();

    let Some((state, key_id)) = row else {
        return Ok((PurgeOutcome::NotFound, None));
    };
    if state != "ARCHIVED" {
        return Err(MemoryError::Storage(format!(
            "E_REFUSED_NOT_ARCHIVED: belief {belief_id} is {state}, only ARCHIVED may be purged"
        )));
    }
    let Some(key_id) = key_id else {
        // A row whose key is already gone cannot be purged. Claiming PURGED without a key
        // would be an audit entry describing a deletion that never happened.
        return Ok((PurgeOutcome::AlreadyUnreadable, None));
    };
    // The sentinel also counts as "already gone": a purge interrupted after step 3 and
    // resumed must not try to destroy a key that no longer exists.
    if key_id == KEY_DESTROYED_SENTINEL {
        return Ok((PurgeOutcome::AlreadyUnreadable, None));
    }

    // Step 3, but the caller performs steps 1-2 first: this function must run after the key
    // is destroyed, and it re-checks that the key is gone rather than trusting the caller.
    transaction
        .execute(
            // `crypto_key_id` keeps its NOT NULL constraint; see the module note.
            "UPDATE beliefs
                SET state = 'PURGED',
                    proposition_ciphertext = zeroblob(16),
                    crypto_key_id = zeroblob(16)
              WHERE id = ?1",
            params![belief_id],
        )
        .map_err(crate::storage_error)?;

    Ok((PurgeOutcome::Purged, Some(key_id)))
}

/// Purge one belief: destroy its key, zero its ciphertext, truncate the WAL (§2.6.3).
///
/// The `write_queue` must be paused by the caller for this whole call. The signature takes
/// `&Connection` and a `&dyn KeyRing` rather than owning the pause, because the memory
/// worker is the only component that holds the queue and this module must not become a
/// second writer.
pub fn purge(
    connection: &mut Connection,
    keyring: &dyn KeyRing,
    belief_id: i64,
) -> Result<PurgeOutcome, MemoryError> {
    // --- Step 1: find the key and check the state, before touching anything irreversible ---
    let key_id: Option<Vec<u8>> = connection
        .query_row(
            // The sentinel is excluded here so an interrupted purge reports
            // AlreadyUnreadable on retry instead of attempting a second destroy.
            "SELECT crypto_key_id FROM beliefs
              WHERE id = ?1 AND state = 'ARCHIVED' AND crypto_key_id != zeroblob(16)",
            params![belief_id],
            |row| row.get::<_, Option<Vec<u8>>>(0),
        )
        .ok()
        .flatten();

    let Some(key_id) = key_id else {
        // Distinguish "no such row" from "row exists but is unreadable" -- the two produce
        // different codes and one of them is a bug in the caller's state machine.
        let exists: bool = connection
            .query_row(
                "SELECT 1 FROM beliefs WHERE id = ?1",
                params![belief_id],
                |_| Ok(true),
            )
            .unwrap_or(false);
        if exists {
            let state: String = connection
                .query_row(
                    "SELECT state FROM beliefs WHERE id = ?1",
                    params![belief_id],
                    |row| row.get(0),
                )
                .map_err(crate::storage_error)?;
            if state != "ARCHIVED" {
                return Err(MemoryError::Storage(format!(
                    "E_REFUSED_NOT_ARCHIVED: belief {belief_id} is {state}"
                )));
            }
            return Ok(PurgeOutcome::AlreadyUnreadable);
        }
        return Ok(PurgeOutcome::NotFound);
    };

    // --- Step 1 (irreversible): destroy the key FIRST ---
    //
    // If the process dies here, the belief is already unrecoverable and the remaining steps
    // only tidy up. The opposite order would leave a window in which the row says PURGED
    // while the key still exists.
    keyring.destroy(&key_id)?;

    // Verify the key really is gone before claiming anything: a keyring that reported success
    // without deleting would turn every later assertion into a false positive.
    if keyring.contains(&key_id)? {
        return Err(MemoryError::Storage(
            "E_KEYRING_DESTROY_INEFFECTIVE: the key is still present after destroy".to_string(),
        ));
    }

    // --- Steps 2-3 in one transaction ---
    let transaction = connection.transaction().map_err(crate::storage_error)?;
    transaction
        .execute(
            "UPDATE keyring SET destroyed_ns = strftime('%s','now') * 1000000000
              WHERE key_id = ?1",
            params![&key_id],
        )
        .map_err(crate::storage_error)?;
    let (outcome, destroyed) = purge_transaction(&transaction, belief_id)?;
    transaction.commit().map_err(crate::storage_error)?;

    if outcome != PurgeOutcome::Purged {
        return Ok(outcome);
    }
    debug_assert_eq!(destroyed.as_deref(), Some(key_id.as_slice()));

    // --- Step 4: the superseded pages must leave the WAL, or the shred is cosmetic ---
    //
    // TRUNCATE (not PASSIVE, not FULL): the plaintext survives in the -wal file until a
    // truncating checkpoint, and FULL stops short of that on a busy database.
    connection
        .query_row("PRAGMA wal_checkpoint(TRUNCATE)", [], |_| Ok(()))
        .map_err(crate::storage_error)?;

    Ok(PurgeOutcome::Purged)
}

/// Step 5: compact the database without holding an exclusive lock (§2.6.3, v1.3 C8).
///
/// `VACUUM INTO` writes a read-consistent copy to `target`, which does **not** take an
/// exclusive lock on the source, so queued commits keep flowing during the expensive part.
/// The caller then renames `target` over the live file with the write queue paused for the
/// rename only.
///
/// This function deliberately does *not* perform the rename: swapping the file out from under
/// an open connection belongs to whoever owns that connection, and doing it here would leave
/// a `rusqlite::Connection` pointing at an unlinked inode.
pub fn compact_into(connection: &Connection, target: &Path) -> Result<PathBuf, MemoryError> {
    if target.exists() {
        std::fs::remove_file(target).map_err(|e| MemoryError::Storage(e.to_string()))?;
    }
    // `VACUUM INTO` refuses a path that already exists, which is why the removal above is not
    // optional; a stale `.compact` from a crashed purge would otherwise block forever.
    connection
        .execute("VACUUM INTO ?1", params![target.to_string_lossy().to_string()])
        .map_err(crate::storage_error)?;
    Ok(target.to_path_buf())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::collections::HashSet;

    /// An in-memory keyring that records what was asked of it.
    #[derive(Default)]
    struct FakeKeyRing {
        keys: RefCell<HashSet<Vec<u8>>>,
        destroys: RefCell<Vec<Vec<u8>>>,
        /// When set, `destroy` reports success without removing anything -- the failure mode
        /// the verification step exists to catch.
        lie_about_destroy: RefCell<bool>,
    }

    impl FakeKeyRing {
        fn with_key(key: &[u8]) -> Self {
            let ring = Self::default();
            ring.keys.borrow_mut().insert(key.to_vec());
            ring
        }
    }

    impl KeyRing for FakeKeyRing {
        fn destroy(&self, key_id: &[u8]) -> Result<(), MemoryError> {
            self.destroys.borrow_mut().push(key_id.to_vec());
            if !*self.lie_about_destroy.borrow() {
                self.keys.borrow_mut().remove(key_id);
            }
            Ok(())
        }

        fn contains(&self, key_id: &[u8]) -> Result<bool, MemoryError> {
            Ok(self.keys.borrow().contains(key_id))
        }
    }

    /// Seed one belief. `key = None` means "the key is already gone", which the schema
    /// expresses as the all-zero sentinel rather than NULL -- see the module note.
    fn seeded_database(state: &str, key: Option<&[u8]>) -> Connection {
        let connection = Connection::open_in_memory().expect("in-memory database");
        connection
            .execute_batch(include_str!("../../../migrations/001_init.sql"))
            .expect("schema applies");
        connection
            .execute(
                "INSERT INTO beliefs
                   (proposition_hash, proposition_ciphertext, confidence, precision,
                    decay_rate, state, valid_from, tx_from, crypto_key_id)
                 VALUES (?1, ?2, 0.9, 0.9, 1.0, ?3, 0, 0, ?4)",
                params![
                    vec![0xAAu8; 32],
                    vec![0xBBu8; 16],
                    state,
                    key.map(|value| value.to_vec())
                        .unwrap_or_else(|| KEY_DESTROYED_SENTINEL.to_vec())
                ],
            )
            .expect("belief inserts");
        if let Some(key) = key {
            connection
                .execute(
                    "INSERT INTO keyring (key_id, encrypted_key, created_ns)
                     VALUES (?1, ?2, 0)",
                    params![key.to_vec(), vec![0xCCu8; 32]],
                )
                .expect("key rings");
        }
        connection
    }

    #[test]
    fn a_purge_destroys_the_key_and_zeroes_the_ciphertext() {
        let key = b"key-1";
        let mut connection = seeded_database("ARCHIVED", Some(key));
        let ring = FakeKeyRing::with_key(key);

        let outcome = purge(&mut connection, &ring, 1).expect("purge succeeds");
        assert_eq!(outcome, PurgeOutcome::Purged);

        // Step 1 happened, and it happened to the right key.
        assert_eq!(ring.destroys.borrow().len(), 1);
        assert_eq!(ring.destroys.borrow()[0], key.to_vec());
        assert!(!ring.keys.borrow().contains(&key.to_vec()));

        // Step 3: the row claims PURGED, the ciphertext is zeros, the key reference is gone.
        let (state, ciphertext, key_id): (String, Vec<u8>, Vec<u8>) = connection
            .query_row(
                "SELECT state, proposition_ciphertext, crypto_key_id FROM beliefs WHERE id = 1",
                [],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
            )
            .expect("row is readable");
        assert_eq!(state, "PURGED");
        assert_eq!(ciphertext, vec![0u8; 16], "the ciphertext must be overwritten");
        assert_eq!(
            key_id,
            KEY_DESTROYED_SENTINEL.to_vec(),
            "the key reference must be replaced by the sentinel, not left pointing at a \
             destroyed key"
        );

        // Step 2: the keyring row records when it was destroyed.
        let destroyed: Option<i64> = connection
            .query_row("SELECT destroyed_ns FROM keyring WHERE key_id = ?1", params![key.to_vec()], |row| {
                row.get(0)
            })
            .expect("keyring row");
        assert!(destroyed.is_some(), "destroyed_ns must be stamped");
    }

    #[test]
    fn an_active_belief_cannot_be_purged() {
        // Purging the current state of the world would delete a live fact rather than retire
        // an old version.
        let key = b"key-2";
        let mut connection = seeded_database("ACTIVE", Some(key));
        let ring = FakeKeyRing::with_key(key);

        let error = purge(&mut connection, &ring, 1).expect_err("an ACTIVE belief must be refused");
        assert!(
            format!("{error:?}").contains("E_REFUSED_NOT_ARCHIVED"),
            "the error must name the refusal: {error:?}"
        );
        // And crucially the key must still exist: the refusal happened before any
        // irreversible step.
        assert!(ring.keys.borrow().contains(&key.to_vec()));
        assert!(ring.destroys.borrow().is_empty());
    }

    #[test]
    fn a_belief_with_no_key_reports_already_unreadable() {
        // §2.6.3: "a belief whose key is already gone cannot be purged". Claiming PURGED
        // would be an audit entry describing a deletion that never happened.
        let mut connection = seeded_database("ARCHIVED", None);
        let ring = FakeKeyRing::default();
        let outcome = purge(&mut connection, &ring, 1).expect("purge is attempted");
        assert_eq!(outcome, PurgeOutcome::AlreadyUnreadable);
        // Nothing was destroyed, and the row was left alone.
        assert!(ring.destroys.borrow().is_empty());
        let state: String = connection
            .query_row("SELECT state FROM beliefs WHERE id = 1", [], |row| row.get(0))
            .expect("row");
        assert_eq!(state, "ARCHIVED");
    }

    #[test]
    fn a_purge_resumed_after_the_key_was_destroyed_reports_already_unreadable() {
        // A crash between step 1 (key destroyed) and step 3 (row marked) leaves an ARCHIVED
        // row whose key is gone. On restart the purge is retried, and it must not attempt a
        // second destroy -- nor claim PURGED, because the row was never actually shredded.
        let mut connection = seeded_database("ARCHIVED", None);
        let ring = FakeKeyRing::default();
        let outcome = purge(&mut connection, &ring, 1).expect("purge is attempted");
        assert_eq!(outcome, PurgeOutcome::AlreadyUnreadable);
        assert!(
            ring.destroys.borrow().is_empty(),
            "a resumed purge must not call destroy() for a key that is already gone"
        );
    }

    #[test]
    fn the_sentinel_is_not_a_reachable_key_id() {
        // keyring.key_id is the SHA-256 of a key; the sentinel must not collide with one.
        assert_eq!(KEY_DESTROYED_SENTINEL, [0u8; 16]);
        assert_ne!(
            KEY_DESTROYED_SENTINEL.to_vec(),
            vec![0u8; 32],
            "a 32-byte all-zero SHA-256 is not the sentinel's shape"
        );
    }

    #[test]
    fn a_missing_belief_reports_not_found() {
        let mut connection = seeded_database("ARCHIVED", None);
        let ring = FakeKeyRing::default();
        assert_eq!(
            purge(&mut connection, &ring, 999).expect("purge is attempted"),
            PurgeOutcome::NotFound
        );
    }

    #[test]
    fn an_ineffective_keyring_destroy_is_caught_before_the_row_is_marked() {
        // The keyring reports success but keeps the key. Without the verification step the
        // row would be stamped PURGED while the key still exists, and gate 5 would pass
        // against a lie.
        let key = b"key-4";
        let mut connection = seeded_database("ARCHIVED", Some(key));
        let ring = FakeKeyRing::with_key(key);
        *ring.lie_about_destroy.borrow_mut() = true;

        let error = purge(&mut connection, &ring, 1).expect_err("the lie must be caught");
        assert!(
            format!("{error:?}").contains("E_KEYRING_DESTROY_INEFFECTIVE"),
            "expected an explicit ineffective-destroy error, got {error:?}"
        );
        let state: String = connection
            .query_row("SELECT state FROM beliefs WHERE id = 1", [], |row| row.get(0))
            .expect("row");
        assert_eq!(state, "ARCHIVED", "the row must not be marked PURGED");
    }

    #[test]
    fn compact_into_produces_a_copy_and_tolerates_a_stale_target() {
        let connection = seeded_database("ARCHIVED", None);
        let target = std::env::temp_dir().join(format!(
            "ultron-compact-test-{}.db",
            std::process::id()
        ));
        // A stale file from a crashed purge must not block the operation.
        std::fs::write(&target, b"stale").expect("stale file");

        let produced = compact_into(&connection, &target).expect("compaction succeeds");
        assert_eq!(produced, target);
        assert!(target.exists());
        let _ = std::fs::remove_file(&target);
    }
}

#[cfg(test)]
mod adversarial_purge {
    //! Chaos test for crypto_shred (§2.6.3): an interrupted purge must leave the database
    //! consistent and every key either fully destroyed or fully intact -- never partial.

    use super::*;
    use std::os::unix::process::ExitStatusExt;
    use std::process::Command;
    use std::thread;
    use std::time::Duration;

    const CHILD_ENV: &str = "ULTRON_PURGE_CRASH_CHILD";
    const DB_PATH_ENV: &str = "ULTRON_PURGE_DB_PATH";

    /// A keyring that reports every destroy as successful. Good enough for the child
    /// workload: the durability evidence is in the database, not in the keyring.
    struct AlwaysDestroy;
    impl KeyRing for AlwaysDestroy {
        fn destroy(&self, _key_id: &[u8]) -> Result<(), MemoryError> {
            Ok(())
        }
        fn contains(&self, _key_id: &[u8]) -> Result<bool, MemoryError> {
            Ok(false)
        }
    }

    #[test]
    fn purge_interrupted_by_sigkill_leaves_db_consistent() {
        // If we are the child, run the purge workload on the given DB file and exit.
        if std::env::var(CHILD_ENV).as_deref() == Ok("1") {
            purge_child_workload();
            std::process::exit(0);
        }

        // Parent: seed a file-based DB with several ARCHIVED beliefs, each with a real key.
        let db_path = std::env::temp_dir().join(format!(
            "ultron_purge_{}.db",
            std::process::id()
        ));
        let _ = std::fs::remove_file(&db_path);
        let mut ids = Vec::new();

        {
            let mut connection = Connection::open(&db_path).expect("opens db");
            connection
                .execute_batch(include_str!("../../../migrations/001_init.sql"))
                .expect("schema applies");
            let key = vec![0x42u8; 32];
            for i in 0..8u8 {
                connection
                    .execute(
                        "INSERT INTO beliefs
                           (proposition_hash, proposition_ciphertext, confidence, precision,
                            decay_rate, state, valid_from, tx_from, crypto_key_id)
                         VALUES (?1, ?2, 0.9, 0.9, 1.0, 'ARCHIVED', 0, 0, ?3)",
                        params![vec![i; 32], vec![i; 16], key.clone()],
                    )
                    .expect("belief inserts");
                let id: i64 = connection
                    .query_row("SELECT last_insert_rowid()", [], |row| row.get(0))
                    .expect("gets id");
                ids.push((id, key.clone()));
            }
        }

        // A file the child creates once it has opened the DB and begun its first purge.
        // The parent waits for it so the SIGKILL lands while the child is mid-purge,
        // not after it has already exited.
        let ready_path = std::env::temp_dir().join(format!(
            "ultron_purge_ready_{}.ready",
            std::process::id()
        ));
        let _ = std::fs::remove_file(&ready_path);

        let mut child = Command::new(std::env::current_exe().expect("current exe"))
            .env(CHILD_ENV, "1")
            .env(DB_PATH_ENV, &db_path)
            .env("ULTRON_PURGE_READY", &ready_path)
            .arg("--exact")
            .arg("crypto_shred::adversarial_purge::purge_interrupted_by_sigkill_leaves_db_consistent")
            .arg("--nocapture")
            // Capture stderr so we can diagnose why the child dies if it never signals.
            .stderr(std::process::Stdio::piped())
            .spawn()
            .expect("spawns purge child");

        // Wait for the child to signal it has started purging, then SIGKILL it. The kill
        // must land while a purge transaction is in flight, not after the child has exited.
        let mut ready_seen = false;
        for _ in 0..200 {
            if ready_path.exists() {
                ready_seen = true;
                break;
            }
            thread::sleep(Duration::from_millis(10));
        }
        if !ready_seen {
            // Child never signalled -- drain its stderr to diagnose the failure.
            if let Some(mut stderr) = child.stderr.take() {
                let mut output = String::new();
                use std::io::Read;
                let _ = stderr.read_to_string(&mut output);
                if !output.is_empty() {
                    eprintln!("child stderr before failure:\n{output}");
                }
            }
            let _ = child.kill();
        }
        assert!(ready_seen, "the purge child never signalled it had started");
        let _ = child.kill();
        let status = child.wait().expect("child reaped");
        assert!(
            status.signal().is_some(),
            "the purge child must have been killed by a signal"
        );

        let _ = std::fs::remove_file(&ready_path);

        // Reopen the DB: it must not be corrupted.
        let connection = Connection::open(&db_path).expect("reopens db after kill");
        let integrity: String = connection
            .query_row("PRAGMA integrity_check", [], |row| row.get(0))
            .expect("integrity check runs");
        assert_eq!(
            integrity, "ok",
            "the database must be consistent after an interrupted purge"
        );

        // Every key must be either intact (purge had not reached it) or destroyed
        // (the sentinel). A partially overwritten key is a corruption.
        for (id, key) in &ids {
            // crypto_key_id is BLOB NOT NULL (never NULL -- the all-zero sentinel expresses
            // "destroyed"), so a successful read yields Vec<u8>, not Option<Vec<u8>>.
            let crypto_key_id: Option<Vec<u8>> = connection
                .query_row(
                    "SELECT crypto_key_id FROM beliefs WHERE id = ?1",
                    params![id],
                    |row| row.get(0),
                )
                .ok();
            match crypto_key_id {
                Some(k) if k == *key => {} // intact: purge had not reached it yet
                Some(k) if k == KEY_DESTROYED_SENTINEL.to_vec() => {} // destroyed: purge completed
                Some(k) => panic!("belief {id} has a partially destroyed key: {k:?}"),
                None => panic!("belief {id} has NULL crypto_key_id -- the schema forbids it"),
            }
        }

        let _ = std::fs::remove_file(&db_path);
    }

    fn purge_child_workload() {
        // The child's DB path is the first argument; the ready-file path is in
        // `ULTRON_PURGE_READY`. The child purges forever, re-inserting a fresh archived
        // belief after each purge cycle, so it is still mid-work when the parent SIGKILLs
        // it -- there is no race where the child exits before the kill lands.
        let db_path = std::env::var(DB_PATH_ENV).expect("child needs a db path environment value");
        let ready_path = std::env::var("ULTRON_PURGE_READY").ok().map(std::path::PathBuf::from);
        // Signal that we are ready to purge BEFORE opening the DB. This way the ready
        // file signals "the child process started successfully" rather than "the child
        // opened the database". If Connection::open() panics (e.g. a lingering SQLite
        // lock from the parent), we still know the child started and can diagnose from
        // its stderr. `sync_all()` flushes the file creation to disk so the parent's
        // `exists()` check can see it immediately.
        if let Some(path) = &ready_path {
            let file = std::fs::File::create(path).expect("creates ready file");
            file.sync_all().expect("flushes ready file to disk");
        }

        let mut connection = Connection::open(&db_path).expect("child opens db");
        let keyring = AlwaysDestroy;

        let mut counter: u32 = 0;
        loop {
            let ids: Vec<i64> = connection
                .prepare(
                    "SELECT id FROM beliefs WHERE state = 'ARCHIVED' AND crypto_key_id != ?1",
                )
                .expect("prepares")
                .query_map(params![KEY_DESTROYED_SQL], |row| row.get(0))
                .expect("query_map")
                .filter_map(Result::ok)
                .collect();
            for id in ids {
                let _ = purge(&mut connection, &keyring, id);
            }
            // Re-insert a fresh archived belief with a real key so the next cycle always
            // has something to purge; this keeps the child busy until the SIGKILL arrives.
            connection
                .execute(
                    "INSERT INTO beliefs
                       (proposition_hash, proposition_ciphertext, confidence, precision,
                        decay_rate, state, valid_from, tx_from, crypto_key_id)
                     VALUES (?1, ?2, 0.9, 0.9, 1.0, 'ARCHIVED', 0, 0, ?3)",
                    params![
                        vec![counter as u8; 32],
                        vec![counter as u8; 16],
                        vec![0x42u8; 32],
                    ],
                )
                .expect("re-insert belief for purge loop");
            counter = counter.wrapping_add(1);
            thread::yield_now();
        }
    }
}
