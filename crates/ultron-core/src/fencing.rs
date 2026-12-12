//! Per-resource lease manager (§4.4, Phase 2).
//!
//! Every side-effecting action goes through a lease: a worker acquires one for the resource it
//! is about to touch, and must call [`LeaseManager::is_valid`] **immediately before** the
//! effect. The lease is the fencing token: a worker that was paused long enough to be
//! superseded (by the supervisor's restart policy, by another worker, or by a revoke) will
//! find its lease stale and must not act.
//!
//! ## Why generation numbers and not just expiry
//!
//! Expiry alone cannot detect a stalled holder. Consider worker A holding a lease, paused for
//! longer than the TTL by a `SIGSTOP`: its lease expires, worker B acquires the same resource,
//! and then A wakes up and acts. A-only expiry checks pass for both, because A's check happens
//! before it notices the clock. The generation number fixes this: B's acquisition increments
//! the generation, so A's lease -- carrying the old generation -- is reported `Stale` rather
//! than `Expired`, and the distinction matters because `Stale` is a *fence trip* that must
//! abort the DAG node, not a recoverable re-acquire.
//!
//! ## TTL by resource class (§4.4)
//!
//! | Class | TTL | Why |
//! |---|---|---|
//! | `app://*` | 30 s | one UI action plus its tool call |
//! | `file:///home/*` | 5 s | a write that should complete fast |
//! | `file:///etc/*`, `file:///usr/*` | 2 s | read-only expected |
//! | `shell://*` | 10 s | exec plus observe |
//! | `net://*` | 15 s | a network round trip |
//!
//! The TTL is a property of the *resource*, not of the caller, which is why it is derived
//! from the URI here instead of being passed in. A caller-supplied TTL lets a worker that
//! expects to be slow grant itself a long lease, which inverts the purpose.

use std::collections::HashMap;
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};

/// A held lease. Carries its generation, which is the fencing token.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Lease {
    pub resource_uri: String,
    pub generation: u64,
    /// The pid of the holder. Diagnostic: it appears in `LeaseError::Held` so a blocked
    /// worker can name who is in the way.
    pub holder_pid: u32,
    pub granted_ns: u64,
    pub expires_ns: u64,
}

impl Lease {
    /// Is this lease still within its TTL at `now_ns`?
    ///
    /// Split out from [`LeaseManager::is_valid`] because a worker should be able to check its
    /// own lease without holding the registry lock -- and because a test can inject `now_ns`
    /// instead of sleeping to a boundary, which would be a race.
    pub fn is_live_at(&self, now_ns: u64) -> bool {
        now_ns < self.expires_ns
    }
}

/// Why a lease operation failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LeaseError {
    /// Another holder has the resource. The generation is included so the caller can tell a
    /// fresh competitor from a stale one.
    Held { holder_pid: u32, generation: u64 },
    /// The lease's generation is no longer the current one: someone acquired the resource
    /// after this lease was issued. This is a fence trip -- the action must not proceed.
    Stale { expected: u64, actual: u64 },
    NotFound,
    Expired,
}

impl std::fmt::Display for LeaseError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Held {
                holder_pid,
                generation,
            } => write!(formatter, "E_LEASE_HELD: pid {holder_pid} generation {generation}"),
            Self::Stale { expected, actual } => {
                write!(formatter, "E_LEASE_STALE: expected {expected}, current {actual}")
            }
            Self::NotFound => write!(formatter, "E_LEASE_NOT_FOUND"),
            Self::Expired => write!(formatter, "E_LEASE_EXPIRED"),
        }
    }
}

impl std::error::Error for LeaseError {}

/// One resource's current lease state.
#[derive(Debug, Clone)]
struct Slot {
    generation: u64,
    lease: Option<Lease>,
}

/// The lease table.
///
/// `Clone` is deliberately not implemented: a copied lease table would let two components
/// each believe they are the authority, and "there is one registry" is half of what makes the
/// fencing token meaningful.
///
/// ## Concurrency
///
/// The whole table sits behind one [`Mutex`]. Every public method takes `&self`, so a
/// `LeaseManager` can be shared between threads (`Arc<LeaseManager>`) and contended by a
/// thundering herd of workers: `acquire` is atomic with respect to every other operation,
/// so exactly one caller wins a contested resource.
#[derive(Debug)]
pub struct LeaseManager {
    slots: Mutex<HashMap<String, Slot>>,
    /// Monotonic source of generations. Never reset, never reused, even across a resource's
    /// full lifecycle -- a generation that could repeat would un-stale an old lease.
    next_generation: AtomicU64,
}

impl Default for LeaseManager {
    fn default() -> Self {
        Self {
            slots: Mutex::new(HashMap::new()),
            next_generation: AtomicU64::new(0),
        }
    }
}

impl LeaseManager {
    pub fn new() -> Self {
        Self::default()
    }

    /// The §4.4 default TTL for a resource URI, in nanoseconds.
    ///
    /// Longest prefix wins, so `file:///home/x` gets 5 s rather than falling through to the
    /// 2 s `file://` default. Order in the table below is significant and checked by a test.
    pub fn ttl_for(resource_uri: &str) -> u64 {
        const SEC: u64 = 1_000_000_000;
        // Ordered most-specific first.
        if resource_uri.starts_with("app://") {
            30 * SEC
        } else if resource_uri.starts_with("file:///home/") {
            5 * SEC
        } else if resource_uri.starts_with("file:///etc/") || resource_uri.starts_with("file:///usr/") {
            2 * SEC
        } else if resource_uri.starts_with("shell://") {
            10 * SEC
        } else if resource_uri.starts_with("net://") || resource_uri.starts_with("cdp://") {
            // `cdp://` is not in §4.4's table. It is a network round trip to the debugger
            // port, so the `net://` TTL is the defensible default; inventing a distinct one
            // would be a policy change, not an implementation detail.
            15 * SEC
        } else {
            // An unrecognised scheme gets the shortest TTL in the table: an unknown resource
            // class should be hard to hold, not easy.
            2 * SEC
        }
    }

    fn next_generation(&self) -> u64 {
        // Relaxed is sufficient: the value is only ever used as a monotonic label, and every
        // use is followed by a lock acquisition on the map that orders it.
        self.next_generation.fetch_add(1, Ordering::Relaxed) + 1
    }

    /// Acquire a lease, or fail because one is held.
    ///
    /// An expired lease is replaced rather than refused: a holder that died without releasing
    /// must not deadlock the resource forever. The generation still increments, so the dead
    /// holder's lease is `Stale` if it ever returns.
    pub fn acquire(&self, resource_uri: &str, holder_pid: u32, now_ns: u64) -> Result<Lease, LeaseError> {
        let generation = self.next_generation();
        let ttl = Self::ttl_for(resource_uri);
        let lease = Lease {
            resource_uri: resource_uri.to_string(),
            generation,
            holder_pid,
            granted_ns: now_ns,
            expires_ns: now_ns.saturating_add(ttl),
        };

        let mut slots = self.slots.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        match slots.get_mut(resource_uri) {
            Some(slot) => {
                if let Some(existing) = &slot.lease {
                    if existing.is_live_at(now_ns) {
                        return Err(LeaseError::Held {
                            holder_pid: existing.holder_pid,
                            generation: existing.generation,
                        });
                    }
                }
                slot.generation = generation;
                slot.lease = Some(lease.clone());
                Ok(lease)
            }
            None => {
                slots.insert(
                    resource_uri.to_string(),
                    Slot {
                        generation,
                        lease: Some(lease.clone()),
                    },
                );
                Ok(lease)
            }
        }
    }

    /// Extend a lease's TTL, keeping its generation.
    ///
    /// Refuses if the lease is stale: renewing a fence-tripped lease would let a superseded
    /// holder re-establish authority it has lost.
    pub fn renew(&self, lease: &Lease, now_ns: u64) -> Result<Lease, LeaseError> {
        let mut slots = self.slots.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let slot = slots.get_mut(&lease.resource_uri).ok_or(LeaseError::NotFound)?;
        if slot.generation != lease.generation {
            return Err(LeaseError::Stale {
                expected: lease.generation,
                actual: slot.generation,
            });
        }
        if !lease.is_live_at(now_ns) {
            return Err(LeaseError::Expired);
        }
        let renewed = Lease {
            expires_ns: now_ns.saturating_add(Self::ttl_for(&lease.resource_uri)),
            ..lease.clone()
        };
        slot.lease = Some(renewed.clone());
        Ok(renewed)
    }

    /// Release a lease. Idempotent: releasing twice is not an error, because a worker that
    /// died mid-cleanup will release again on restart.
    pub fn release(&self, lease: &Lease) {
        let mut slots = self.slots.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        if let Some(slot) = slots.get_mut(&lease.resource_uri) {
            // Only clear if this lease is the current one. Clearing unconditionally would let
            // a superseded holder release the new holder's lease.
            if slot.generation == lease.generation {
                slot.lease = None;
            }
        }
    }

    /// Revoke whatever holds this resource and fence everything already issued.
    ///
    /// The generation increments even though nothing is granted, so every outstanding lease
    /// for the resource becomes `Stale` immediately. Without that, a revoked holder could keep
    /// acting until its TTL ran out.
    pub fn revoke(&self, resource_uri: &str, _reason: &str) -> bool {
        let generation = self.next_generation();
        let mut slots = self.slots.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        match slots.get_mut(resource_uri) {
            Some(slot) => {
                slot.lease = None;
                slot.generation = generation;
                true
            }
            None => {
                // Record the fence anyway: a lease issued later must not carry a generation
                // that an earlier, already-revoked holder could match.
                slots.insert(
                    resource_uri.to_string(),
                    Slot {
                        generation,
                        lease: None,
                    },
                );
                false
            }
        }
    }

    /// The check a worker makes immediately before its side effect.
    ///
    /// Order matters: **stale before expired**. A superseded lease is a fence trip and must
    /// abort the DAG node; an expired-but-current lease is recoverable by re-acquiring. If
    /// expiry were checked first, a superseded holder whose lease had also expired would be
    /// told "expired" and would re-acquire -- taking the resource from the holder that
    /// superseded it.
    pub fn is_valid(&self, lease: &Lease, now_ns: u64) -> Result<(), LeaseError> {
        let slots = self.slots.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let slot = slots.get(&lease.resource_uri).ok_or(LeaseError::NotFound)?;
        if slot.generation != lease.generation {
            return Err(LeaseError::Stale {
                expected: lease.generation,
                actual: slot.generation,
            });
        }
        match &slot.lease {
            Some(current) if current.generation == lease.generation => {}
            // The slot's generation matches but no lease is held: it was revoked or released.
            _ => return Err(LeaseError::Expired),
        }
        if !lease.is_live_at(now_ns) {
            return Err(LeaseError::Expired);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SEC: u64 = 1_000_000_000;

    #[test]
    fn ttl_matches_the_blueprint_table() {
        assert_eq!(LeaseManager::ttl_for("app://slack"), 30 * SEC);
        assert_eq!(LeaseManager::ttl_for("file:///home/t/notes.txt"), 5 * SEC);
        assert_eq!(LeaseManager::ttl_for("file:///etc/hosts"), 2 * SEC);
        assert_eq!(LeaseManager::ttl_for("file:///usr/share/x"), 2 * SEC);
        assert_eq!(LeaseManager::ttl_for("shell://ls"), 10 * SEC);
        assert_eq!(LeaseManager::ttl_for("net://example"), 15 * SEC);
    }

    #[test]
    fn the_most_specific_prefix_wins() {
        // A `file:///home/` URI must not fall through to the 2 s `file:` default, and an
        // unrecognised scheme must get the shortest TTL rather than the longest.
        assert_eq!(LeaseManager::ttl_for("file:///home/x"), 5 * SEC);
        assert_eq!(LeaseManager::ttl_for("weird://x"), 2 * SEC);
        assert!(
            LeaseManager::ttl_for("weird://x") <= LeaseManager::ttl_for("app://x"),
            "an unknown class must be hard to hold, not easy"
        );
    }

    #[test]
    fn a_second_acquire_is_refused_while_the_first_is_live() {
        let manager = LeaseManager::new();
        manager.acquire("app://slack", 100, 0).expect("first acquire");
        let error = manager
            .acquire("app://slack", 200, 0)
            .expect_err("the resource is held");
        assert_eq!(
            error,
            LeaseError::Held {
                holder_pid: 100,
                generation: 1
            }
        );
    }

    #[test]
    fn an_expired_lease_is_replaced_and_the_old_holder_is_fenced() {
        // The SIGSTOP scenario: A holds, expires, B acquires, A wakes up.
        let manager = LeaseManager::new();
        let a = manager.acquire("app://slack", 100, 0).expect("A acquires");
        // 31 s later A's 30 s lease is dead.
        let b = manager
            .acquire("app://slack", 200, 31 * SEC)
            .expect("B acquires the expired resource");

        assert!(b.generation > a.generation);
        // A's post-wake check must report Stale, not Expired: Stale is a fence trip.
        assert_eq!(
            manager.is_valid(&a, 31 * SEC),
            Err(LeaseError::Stale {
                expected: a.generation,
                actual: b.generation
            })
        );
        // And B is fine.
        assert!(manager.is_valid(&b, 31 * SEC).is_ok());
    }

    #[test]
    fn stale_is_reported_before_expired_for_a_superseded_lease() {
        // If expiry were checked first, a superseded holder whose lease had also expired
        // would be told "expired" and would re-acquire, stealing the resource back.
        let manager = LeaseManager::new();
        let a = manager.acquire("app://slack", 100, 0).expect("A acquires");
        let b = manager.acquire("app://slack", 200, 31 * SEC).expect("B acquires");
        // Now ask much later still, when B's lease has ALSO expired.
        let verdict = manager.is_valid(&a, 1_000 * SEC);
        assert!(
            matches!(verdict, Err(LeaseError::Stale { .. })),
            "a superseded lease must report Stale however late it is checked, got {verdict:?}"
        );
        let _ = b;
    }

    #[test]
    fn a_live_lease_validates_and_a_lapsed_one_expires() {
        let manager = LeaseManager::new();
        let lease = manager.acquire("file:///home/t/x", 7, 0).expect("acquire");
        assert!(manager.is_valid(&lease, 0).is_ok());
        assert!(manager.is_valid(&lease, 5 * SEC - 1).is_ok());
        assert_eq!(
            manager.is_valid(&lease, 5 * SEC),
            Err(LeaseError::Expired),
            "the TTL boundary is exclusive"
        );
    }

    #[test]
    fn revoke_fences_every_outstanding_lease() {
        let manager = LeaseManager::new();
        let lease = manager.acquire("app://slack", 100, 0).expect("acquire");
        assert!(manager.is_valid(&lease, 0).is_ok());
        assert!(manager.revoke("app://slack", "user pressed stop"));
        // Immediately stale, without waiting for the TTL to run out.
        assert!(matches!(
            manager.is_valid(&lease, 0),
            Err(LeaseError::Stale { .. })
        ));
    }

    #[test]
    fn revoking_an_unknown_resource_still_fences_it() {
        // Otherwise the first lease issued for that resource would carry a generation an
        // earlier revoked holder could match.
        let manager = LeaseManager::new();
        assert!(!manager.revoke("app://never-seen", "pre-emptive"));
        let lease = manager.acquire("app://never-seen", 1, 0).expect("acquire");
        // The recorded fence generation is lower than the new lease's, so it is valid.
        assert!(manager.is_valid(&lease, 0).is_ok());
    }

    #[test]
    fn renew_refuses_a_stale_lease() {
        // Renewing a fence-tripped lease would let a superseded holder re-establish authority.
        let manager = LeaseManager::new();
        let a = manager.acquire("shell://x", 100, 0).expect("A acquires");
        let _b = manager.acquire("shell://x", 200, 11 * SEC).expect("B acquires");
        assert!(matches!(
            manager.renew(&a, 11 * SEC),
            Err(LeaseError::Stale { .. })
        ));
    }

    #[test]
    fn renew_extends_the_ttl_for_the_current_holder() {
        let manager = LeaseManager::new();
        let lease = manager.acquire("net://x", 1, 0).expect("acquire");
        let renewed = manager.renew(&lease, 10 * SEC).expect("renew");
        assert_eq!(renewed.generation, lease.generation);
        assert!(manager.is_valid(&renewed, 20 * SEC).is_ok());
    }

    #[test]
    fn a_superseded_holder_cannot_release_the_new_holders_lease() {
        // Clearing unconditionally would let the stalled worker release B's lease on wake.
        let manager = LeaseManager::new();
        let a = manager.acquire("app://slack", 100, 0).expect("A acquires");
        let b = manager.acquire("app://slack", 200, 31 * SEC).expect("B acquires");
        manager.release(&a);
        assert!(
            manager.is_valid(&b, 31 * SEC).is_ok(),
            "A's release must not clear B's lease"
        );
    }

    #[test]
    fn generation_numbers_are_never_reused() {
        let manager = LeaseManager::new();
        let mut seen = std::collections::HashSet::new();
        for round in 0..50u64 {
            let lease = manager
                .acquire("app://slack", 1, round * 40 * SEC)
                .expect("acquire after expiry");
            assert!(seen.insert(lease.generation), "generation reused");
            manager.release(&lease);
        }
    }

    #[test]
    fn release_is_idempotent() {
        let manager = LeaseManager::new();
        let lease = manager.acquire("app://x", 1, 0).expect("acquire");
        manager.release(&lease);
        manager.release(&lease);
        // And a fresh acquire succeeds afterwards.
        manager.acquire("app://x", 2, 0).expect("re-acquire");
    }

    #[test]
    fn an_unknown_lease_is_not_found() {
        let manager = LeaseManager::new();
        let ghost = Lease {
            resource_uri: "app://nothing".to_string(),
            generation: 1,
            holder_pid: 1,
            granted_ns: 0,
            expires_ns: u64::MAX,
        };
        assert_eq!(manager.is_valid(&ghost, 0), Err(LeaseError::NotFound));
    }
}

#[cfg(test)]
mod adversarial_fencing {
    //! Chaos test for the lease manager (§4.4): a thundering herd of workers contending
    //! for one resource.

    use super::*;
    use std::sync::Arc;

    #[test]
    fn thundering_herd_grants_exactly_one_lease() {
        // 1,000 threads acquire the same app://slack lease concurrently. Exactly one may
        // hold it; every loser observes Held. Zero deadlocks, zero double-grants.
        let manager = Arc::new(LeaseManager::new());
        let mut handles = Vec::with_capacity(1_000);

        for pid in 1..=1_000u32 {
            let manager = Arc::clone(&manager);
            handles.push(std::thread::spawn(move || {
                manager.acquire("app://slack", pid, 0)
            }));
        }

        let mut winners = 0u32;
        let mut held = 0u32;
        for handle in handles {
            match handle.join().expect("a contending thread must not panic") {
                Ok(_lease) => winners += 1,
                Err(LeaseError::Held { .. }) => held += 1,
                Err(other) => panic!("unexpected lease error {other:?}"),
            }
        }

        assert_eq!(winners, 1, "exactly one holder may win a contested resource");
        assert_eq!(held, 999, "every loser must report Held, not succeed silently");
    }

    #[test]
    fn thundering_herd_generation_never_repeats() {
        // The winner's generation must be strictly increasing across rounds, so a stale
        // lease from a previous round can never be mistaken for the current one.
        let manager = Arc::new(LeaseManager::new());
        let mut last_generation = 0u64;

        for _round in 0..20u32 {
            let mut handles = Vec::with_capacity(50);
            for pid in 1..=50u32 {
                let manager = Arc::clone(&manager);
                handles.push(std::thread::spawn(move || {
                    manager.acquire("app://slack", pid, 0)
                }));
            }
            let mut winner = None;
            for handle in handles {
                if let Ok(lease) = handle.join().expect("thread must not panic") {
                    winner = Some(lease);
                }
            }
            let lease = winner.expect("exactly one winner per round");
            assert!(
                lease.generation > last_generation,
                "generation {g} must exceed the previous {last}",
                g = lease.generation,
                last = last_generation
            );
            last_generation = lease.generation;
            manager.release(&lease);
        }
    }
}
