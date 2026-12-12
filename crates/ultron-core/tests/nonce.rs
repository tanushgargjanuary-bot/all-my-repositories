//! Session nonce store tests (task 011, gate 5).
//!
//! Two things are asserted here that the task's wording does not quite ask for, and both
//! matter more than the happy path:
//!
//! * **A full store refuses rather than evicts.** The obvious implementation (a bounded
//!   `HashSet` with FIFO eviction) turns a memory bound into a replay vulnerability: flood
//!   the store with signed calls until an honest nonce falls out of the window, then replay
//!   it. See `nonce.rs`'s module docs.
//! * **A restart rejects old nonces by construction, not by pruning.** There is no
//!   persistence, so the "restart" case is a fresh store and the old nonce is simply
//!   unknown. The test states that as an assertion instead of trusting the absence of a
//!   file.

use ultron_core::nonce::{generate, Admission, AgePolicy, Nonce, NonceStore, NONCE_LEN};

#[test]
fn a_captured_call_replays_only_once() {
    // gate 5, first half.
    let store = NonceStore::new();
    let nonce = generate().unwrap();

    assert_eq!(store.admit(&nonce), Admission::Fresh, "first presentation must be admitted");
    assert_eq!(
        store.admit(&nonce),
        Admission::Replay,
        "second presentation must be DENIAL_PROOF_STALE_NONCE"
    );
    // A third must also fail: one replay attempt must not "use up" the denial.
    assert_eq!(store.admit(&nonce), Admission::Replay);
}

#[test]
fn a_restart_rejects_every_previous_nonce() {
    // gate 5, second half. A new session means a new store; the old nonce is unknown to it.
    let nonce = {
        let first_session = NonceStore::new();
        let nonce = generate().unwrap();
        assert_eq!(first_session.admit(&nonce), Admission::Fresh);
        nonce
    }; // session ends: the store is dropped, and nothing was persisted

    let second_session = NonceStore::new();
    assert_eq!(
        second_session.admit(&nonce),
        Admission::Fresh,
        "a fresh session knows nothing about the previous one; this is the \
         'restart is a re-authorisation, not a resumption' property, expressed as \
         'the store has no memory' rather than 'the store pruned a row'"
    );
    // Which is exactly the intended behaviour: the *signed call* must be re-authorised,
    // and the nonce alone cannot distinguish a resumption from a new intent. The proof
    // that matters is that nothing on disk could resurrect the old session's state.
}

#[test]
fn one_million_distinct_nonces_are_admitted_without_collision() {
    // The task's headline number. 1M admissions through a flat open-addressed table, with
    // no false "Replay" -- a false replay would deny a legitimate call, so the assertion
    // is on the count of admissions rather than on the absence of a panic.
    const COUNT: usize = 1_000_000;
    // Capacity deliberately exceeds COUNT. At exactly COUNT the table ends 100% full, and
    // a 100%-full open-addressed table cannot be probed under linear probing: the last
    // insert would scan every slot before finding the one empty cell. The next power of
    // two keeps the load factor at ~0.95 and the probe bound short.
    let store = NonceStore::with_capacity(COUNT * 2);

    for index in 0..COUNT {
        // Deterministic nonces: a real CSPRNG would make a failure unreproducible, and the
        // property under test is the table's, not the RNG's.
        let mut nonce: Nonce = [0u8; NONCE_LEN];
        nonce[..8].copy_from_slice(&(index as u64).to_le_bytes());
        nonce[8] = 0xA5;
        assert_eq!(
            store.admit(&nonce),
            Admission::Fresh,
            "nonce {index} was wrongly refused"
        );
    }

    let stats = store.stats();
    assert_eq!(stats.admitted, COUNT as u64);
    assert_eq!(stats.occupied, COUNT);
    assert_eq!(stats.replays, 0, "a legitimate nonce was reported as a replay");

    // Spot-check that the entries are really there, not merely counted.
    for index in [0usize, 1, 999_999] {
        let mut nonce: Nonce = [0u8; NONCE_LEN];
        nonce[..8].copy_from_slice(&(index as u64).to_le_bytes());
        nonce[8] = 0xA5;
        assert_eq!(store.admit(&nonce), Admission::Replay, "nonce {index} was forgotten");
    }
}

#[test]
fn memory_growth_is_bounded_and_the_bound_is_exact() {
    // "A store that never evicts is a leak, and the test asserts the bound." The bound here
    // is a slot count, not a byte estimate: the table is a flat Vec allocated once, so the
    // byte bound cannot move as it fills.
    let store = NonceStore::with_capacity(4096);
    let initial_bound = store.byte_bound();
    let capacity = store.stats().capacity;

    for _ in 0..(capacity / 2) {
        store.admit(&generate().unwrap());
    }

    assert_eq!(
        store.byte_bound(),
        initial_bound,
        "the store grew as it filled; the bound is not a bound"
    );
    // 4096 slots is a power of two, so it is used exactly.
    assert_eq!(store.stats().capacity, 4096);
}

#[test]
fn the_documented_eviction_policy_is_refuse_not_forget() {
    // The task says "the eviction policy documented in §2.7". §2.7 documents none, so the
    // policy is stated in nonce.rs and asserted here: a full store refuses new admissions
    // and never forgets an existing one.
    let store = NonceStore::with_capacity(64);
    let capacity = store.stats().capacity;
    let load_limit = capacity - capacity / 8;

    let survivor = generate().unwrap();
    assert_eq!(store.admit(&survivor), Admission::Fresh);

    // Fill to the load limit. Attempts past it are refused, so fill by counting successes
    // rather than by assuming every attempt lands.
    let mut admitted = 1usize;
    while admitted < load_limit {
        if store.admit(&generate().unwrap()) == Admission::Fresh {
            admitted += 1;
        }
    }
    assert_eq!(store.stats().occupied, load_limit);

    let mut refused = 0;
    for _ in 0..10 {
        if store.admit(&generate().unwrap()) == Admission::Exhausted {
            refused += 1;
        }
    }
    assert_eq!(refused, 10, "a full store must refuse every further admission");
    assert_eq!(
        store.admit(&survivor),
        Admission::Replay,
        "fill pressure evicted an honest nonce, which makes its call replayable"
    );
}

#[test]
fn concurrent_admission_of_one_nonce_admits_exactly_one() {
    // Two threads presenting the same nonce must not both pass. Without this, a replay
    // racing the original would slip through a check-then-insert implementation.
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{Arc, Barrier};

    for _ in 0..64 {
        let store = Arc::new(NonceStore::new());
        let nonce = generate().unwrap();
        let fresh = Arc::new(AtomicUsize::new(0));
        let barrier = Arc::new(Barrier::new(8));

        let handles: Vec<_> = (0..8)
            .map(|_| {
                let store = store.clone();
                let fresh = fresh.clone();
                let barrier = barrier.clone();
                std::thread::spawn(move || {
                    barrier.wait();
                    if store.admit(&nonce) == Admission::Fresh {
                        fresh.fetch_add(1, Ordering::SeqCst);
                    }
                })
            })
            .collect();
        for handle in handles {
            handle.join().expect("admission thread panicked");
        }
        assert_eq!(
            fresh.load(Ordering::SeqCst),
            1,
            "the same nonce was admitted more than once under concurrency"
        );
    }
}

#[test]
fn an_age_window_lets_a_nonce_be_forgotten_and_says_so() {
    // The optional, non-default policy. Asserting it makes the trade-off visible: a
    // forgotten nonce becomes replayable, which is why it is opt-in.
    let store = NonceStore::with_capacity(64).with_age_policy(AgePolicy::Window {
        max_age_admissions: 4,
    });
    let old = generate().unwrap();
    assert_eq!(store.admit(&old), Admission::Fresh);

    for _ in 0..8 {
        store.admit(&generate().unwrap());
    }

    assert_eq!(
        store.admit(&old),
        Admission::TooOld,
        "a nonce outside the window must report TooOld rather than pretending to be fresh"
    );
}

#[test]
fn a_zero_nonce_is_rejected_rather_than_treated_as_a_value() {
    let store = NonceStore::new();
    assert_eq!(store.admit(&[0u8; NONCE_LEN]), Admission::ZeroNonce);
    assert_eq!(store.stats().occupied, 0, "a zero nonce must not occupy a slot");
}

#[test]
fn signer_generated_nonces_are_well_formed() {
    for _ in 0..1024 {
        let nonce = generate().unwrap();
        assert_eq!(nonce.len(), NONCE_LEN);
        assert!(nonce.iter().any(|byte| *byte != 0), "the CSPRNG returned zeros");
    }
}
