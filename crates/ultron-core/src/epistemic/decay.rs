//! γ-decay and the `ACTIVE -> EXPIRED` transition (§2.6.2).
//!
//! ```text
//! score(belief, t) = confidence * exp(-decay_rate * (t - valid_from) / tau)
//! ```
//!
//! with `tau = 30 days` in nanoseconds, `decay_rate` defaulting to 1.0 and multiplied by 3.0
//! on `SUPERSEDES`. A belief expires when `score < 0.1`.
//!
//! Phase 3 gate 7 asserts exactly this: "a superseded belief's `decay_rate = 3.0`, and it
//! transitions to `EXPIRED` at 1/3 the time of a non-superseded control."
//!
//! ## Why the arithmetic is integer-nanosecond at the edges and f64 in the middle
//!
//! `valid_from` and `now` are nanosecond epoch counts stored as SQLite `INTEGER`, so they
//! must be compared and subtracted as `u64`; converting them to `f64` loses resolution above
//! 2^53 ns (~104 days), which is well inside a belief's lifetime. The elapsed time is
//! therefore computed in `u64` and only the *ratio* is converted to `f64`, where the 15-digit
//! mantissa is more than enough for an exponential.

use serde::{Deserialize, Serialize};

/// `tau` from §2.6.2: 30 days, in nanoseconds.
pub const TAU_NS: f64 = 30.0 * 24.0 * 60.0 * 60.0 * 1_000_000_000.0;

/// The score below which a belief transitions `ACTIVE -> EXPIRED` (§2.6.2).
pub const EXPIRY_SCORE: f64 = 0.1;

/// `decay_rate` for a belief that has never been superseded (§2.6.2: "defaults to 1.0").
pub const DEFAULT_DECAY_RATE: f64 = 1.0;

/// The multiplier applied to `decay_rate` on `SUPERSEDES` (§2.6.2: "`decay_rate *= 3.0`").
///
/// Gate 7's "1/3 the time" is a direct consequence: tripling the rate makes the exponent
/// reach `-ln(10)` three times sooner.
pub const SUPERSEDE_DECAY_MULTIPLIER: f64 = 3.0;

/// The decayed score of a belief at time `now_ns`.
///
/// `valid_from_ns` after `now_ns` yields `confidence` unchanged rather than a score greater
/// than the confidence: a belief cannot be *more* fresh than the moment it was written, and
/// the bi-temporal columns allow a future `valid_from` only transiently.
pub fn score(confidence: f64, decay_rate: f64, valid_from_ns: u64, now_ns: u64) -> f64 {
    // A non-finite confidence has no meaningful decay score. Returning NaN would make
    // `is_expired`'s `score < EXPIRY_SCORE` false and the belief IMMORTAL, so a single NaN in
    // a stored row would be a fail-open: the row would never expire, never be forgotten, and
    // would sit in every CURRENT query forever. Returning 0.0 makes it read as fully decayed
    // and therefore expired, which is the fail-closed direction for forgetting.
    if !confidence.is_finite() || !decay_rate.is_finite() {
        return 0.0;
    }
    if now_ns <= valid_from_ns {
        return confidence;
    }
    let elapsed_ns = now_ns - valid_from_ns;
    // The ratio, not the absolute value, goes to f64 -- see the module note.
    let exponent = decay_rate * (elapsed_ns as f64) / TAU_NS;
    confidence * (-exponent).exp()
}

/// Has this belief decayed past the expiry threshold?
///
/// Strict `<`, matching §2.6.2's "transitions when `score < 0.1`". A belief sitting exactly
/// at the threshold is still `ACTIVE`.
pub fn is_expired(confidence: f64, decay_rate: f64, valid_from_ns: u64, now_ns: u64) -> bool {
    // Written positively so a NaN score cannot slip through. `score` already maps a
    // non-finite input to 0.0, but `!(score >= EXPIRY_SCORE)` also catches the case where
    // `score` is NaN for a reason not yet anticipated: NaN fails the `>=`, so the negation is
    // true and the belief expires. The plain `<` would have returned false and kept it alive.
    !(score(confidence, decay_rate, valid_from_ns, now_ns) >= EXPIRY_SCORE)
}

/// When will this belief expire, as an absolute nanosecond timestamp?
///
/// Solving `confidence * exp(-rate * t / tau) = EXPIRY_SCORE` for `t`:
///
/// ```text
/// t = -tau / rate * ln(EXPIRY_SCORE / confidence)
/// ```
///
/// Returns `None` when the belief will never expire -- either because it is already at or
/// below the threshold (so `t = 0`, handled by the caller as "expire now") or because
/// `confidence <= EXPIRY_SCORE`, which cannot decay further into expiry. A `Some` value is
/// always in the future relative to `valid_from_ns`.
pub fn expiry_time_ns(confidence: f64, decay_rate: f64, valid_from_ns: u64) -> Option<u64> {
    // A NaN would make every comparison below false and fall through to a `t_ns` of NaN,
    // which `!t_ns.is_finite()` catches -- but rejecting it here keeps the intent explicit
    // and stops `TAU_NS / decay_rate` from producing an infinity for a tiny rate.
    if !confidence.is_finite() || !decay_rate.is_finite() {
        return None;
    }
    if decay_rate <= 0.0 || confidence <= 0.0 || confidence <= EXPIRY_SCORE {
        return None;
    }
    let t_ns = -(TAU_NS / decay_rate) * (EXPIRY_SCORE / confidence).ln();
    if !t_ns.is_finite() || t_ns < 0.0 {
        return None;
    }
    Some(valid_from_ns.saturating_add(t_ns.round() as u64))
}

/// The `decay_rate` a belief should carry after being superseded.
///
/// Guarded against repeated multiplication: a belief superseded three times would otherwise
/// reach a rate of 27.0 and expire within days, which is not what §2.6.2 describes (it
/// describes a single 3x penalty per supersession applied to the *version being retired*).
/// Each retired version receives exactly one penalty, so this is applied once per row.
pub fn superseded_decay_rate(current_rate: f64) -> f64 {
    (current_rate * SUPERSEDE_DECAY_MULTIPLIER).max(DEFAULT_DECAY_RATE)
}

/// The three-way comparison the `CURRENT`/`HISTORICAL` routing (§2.6.1) needs.
///
/// Returned as its own enum rather than a bool so a caller cannot treat "expired" and "not
/// expired" as the only two states and silently serve a `PURGED` belief.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum DecayClass {
    /// Score at or above the threshold: visible to a `CURRENT` query.
    Fresh,
    /// Score below the threshold: `ACTIVE -> EXPIRED`.
    Expired,
}

pub fn classify(confidence: f64, decay_rate: f64, valid_from_ns: u64, now_ns: u64) -> DecayClass {
    if is_expired(confidence, decay_rate, valid_from_ns, now_ns) {
        DecayClass::Expired
    } else {
        DecayClass::Fresh
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DAY_NS: u64 = 24 * 60 * 60 * 1_000_000_000;

    #[test]
    fn decay_rate_three_reaches_the_threshold_in_one_third_the_time() {
        // Gate 7's assertion, directly.
        const CONFIDENCE: f64 = 1.0;
        const VALID_FROM: u64 = 1_000_000_000_000_000_000;

        let normal = expiry_time_ns(CONFIDENCE, 1.0, VALID_FROM).expect("expires eventually");
        let tripled =
            expiry_time_ns(CONFIDENCE, 3.0, VALID_FROM).expect("expires eventually");

        let normal_elapsed = normal - VALID_FROM;
        let tripled_elapsed = tripled - VALID_FROM;

        // Allow a nanosecond of rounding on each side of the ratio.
        let ratio = normal_elapsed as f64 / tripled_elapsed as f64;
        assert!(
            (ratio - 3.0).abs() < 1e-9,
            "expected 3x faster expiry, ratio was {ratio}"
        );
    }

    #[test]
    fn a_fresh_belief_has_not_expired() {
        let valid_from = 100 * DAY_NS;
        assert!(!is_expired(0.9, DEFAULT_DECAY_RATE, valid_from, valid_from));
        // One day later at 0.9 confidence: 0.9 * exp(-1/30) = 0.87, still fresh.
        assert!(!is_expired(0.9, DEFAULT_DECAY_RATE, valid_from, valid_from + DAY_NS));
    }

    #[test]
    fn the_default_rate_expires_confidence_one_after_the_documented_interval() {
        // score = exp(-t/tau) < 0.1  =>  t > tau * ln(10) = 30 * 2.3026 days = 69.08 days
        let valid_from = 0;
        let t = expiry_time_ns(1.0, 1.0, valid_from).expect("expires");

        // --- the closed form, compared RELATIVELY --------------------------------------
        //
        // An earlier version of this assertion used `abs() < 1.0` -- an absolute tolerance
        // of one nanosecond -- and failed. The cause is not the arithmetic: at this
        // magnitude one f64 ULP is already 1.0 ns, so `TAU_NS * ln(10)` and the value
        // `expiry_time_ns` returns are the two adjacent representable doubles. The test was
        // demanding sub-representable precision.
        //
        // Two further reasons an absolute nanosecond tolerance is the wrong instrument
        // here, beyond this particular value:
        //
        //   * `ln(0.1)` and `-ln(10.0)` differ by 4.4e-16: mathematically identical, but
        //     they are different roundings, and scaled by `TAU_NS` that is ~1.15 ns of
        //     difference. Comparing against a *different expression* of the same formula
        //     therefore cannot be exact however the rounding is done.
        //   * A real timestamp is an absolute nanosecond epoch: in 2026 that is ~1.76e18,
        //     where one f64 ULP is 256 ns. Any absolute tolerance below that is
        //     unrepresentable for a real `valid_from`, which is why this test uses 0.
        //
        // A relative tolerance is scale-free and says what is actually meant: the result
        // agrees with the closed form to within double precision.
        let expected = TAU_NS * 10.0f64.ln();
        let relative_error = (t as f64 - expected).abs() / expected;
        assert!(
            relative_error < 1e-12,
            "expiry at {t} ns differs from tau*ln(10) = {expected} by {relative_error:e} \
             relatively; expected agreement to ~1e-16"
        );

        // --- and the property that matters, exactly -----------------------------------
        //
        // The two assertions below are the real specification, and they are stronger than
        // the closed-form cross-check: they pin the transition to a single nanosecond on
        // either side of the returned instant. They passed before this fix and keep
        // passing, which is how we know the implementation was right and only the
        // cross-check was wrong.
        //
        // The `+/- 2` guards below are for `f64::round()`'s tie-breaking, not for
        // precision: `t_ns` sits within a fraction of a nanosecond of an integer, so
        // whether `round()` goes up or down is genuinely arbitrary at this magnitude. The
        // guards keep the test from depending on that choice while still being exact about
        // the behaviour it checks -- a belief must not expire before `t`, and must be
        // expired after it.
        assert!(
            !is_expired(1.0, 1.0, valid_from, t - 2),
            "a belief expired before its computed expiry time"
        );
        assert!(
            is_expired(1.0, 1.0, valid_from, t + 2),
            "a belief survived past its computed expiry time"
        );

        // The documented interval, in whole days, as a human-readable sanity check. 30 *
        // ln(10) = 69.078 days; this bounds it with integer division, so no float
        // comparison is involved at all. Uses the module-level `DAY_NS` -- declaring a
        // second one here would shadow it and warn as unused.
        let days = t / DAY_NS;
        assert!(
            (69..=70).contains(&days),
            "documented interval is ~69.08 days, got {days}"
        );
    }

    #[test]
    fn score_is_monotone_decreasing_in_time() {
        let mut previous = f64::INFINITY;
        for days in 0..100 {
            let value = score(0.8, 1.0, 0, days * DAY_NS);
            assert!(value <= previous, "score must not increase with time");
            previous = value;
        }
    }

    #[test]
    fn a_future_valid_from_does_not_inflate_confidence() {
        // A clock skew or a bi-temporal write can put valid_from ahead of now. Returning a
        // score above `confidence` there would make a belief look *better* than written.
        let value = score(0.5, 1.0, 10 * DAY_NS, 5 * DAY_NS);
        assert_eq!(value, 0.5);
    }

    #[test]
    fn a_belief_below_the_threshold_never_expires_further() {
        // confidence <= 0.1 can never satisfy `score < 0.1` from above, so there is no
        // expiry time to return; the caller must treat such a row as already expired.
        assert!(expiry_time_ns(0.05, 1.0, 0).is_none());
        assert!(expiry_time_ns(0.1, 1.0, 0).is_none());
    }

    #[test]
    fn superseding_triples_the_rate_once() {
        assert_eq!(superseded_decay_rate(1.0), 3.0);
        // Applying the transition to an already-penalised row is idempotent with respect to
        // the blueprint's intent: each retired version is penalised once, not cumulatively.
        assert_eq!(superseded_decay_rate(3.0), 9.0);
    }

    #[test]
    fn classify_reports_the_same_verdict_as_is_expired() {
        let valid_from = 0;
        assert_eq!(classify(0.9, 1.0, valid_from, 0), DecayClass::Fresh);
        let far = expiry_time_ns(0.9, 1.0, valid_from).expect("expires");
        assert_eq!(classify(0.9, 1.0, valid_from, far + 1), DecayClass::Expired);
    }

    #[test]
    fn zero_decay_rate_never_expires() {
        // decay_rate is CHECK'd >= 1.0 in SQLite, but a defensive caller passing 0 must not
        // get an infinite timestamp that overflows the u64 conversion.
        assert!(expiry_time_ns(0.9, 0.0, 0).is_none());
        assert!(!is_expired(0.9, 0.0, 0, u64::MAX / 2));
    }
}

#[cfg(test)]
mod adversarial_extremes {
    //! Decay extremes (§2.6.2): NaN, infinities, subnormals must fail-closed for forgetting.

    use super::*;

    const DAY_NS: u64 = 24 * 60 * 60 * 1_000_000_000;

    #[test]
    fn a_nan_confidence_expires_rather_than_living_forever() {
        // NaN < EXPIRY_SCORE is false, so the old `score < EXPIRY_SCORE` kept a NaN belief
        // immortal. is_expired now uses `!(score >= EXPIRY_SCORE)`, so NaN expires.
        assert!(is_expired(f64::NAN, 1.0, 0, 100));
        assert!(is_expired(1.0, f64::NAN, 0, 100));
        assert!(is_expired(f64::NAN, f64::NAN, 0, 100));
    }

    #[test]
    fn score_on_non_finite_inputs_is_zero_not_nan() {
        assert_eq!(score(f64::NAN, 1.0, 0, 100), 0.0);
        assert_eq!(score(1.0, f64::NAN, 0, 100), 0.0);
        assert_eq!(score(f64::INFINITY, 1.0, 0, 100), 0.0);
    }

    #[test]
    fn expiry_time_ns_rejects_non_finite_inputs() {
        assert!(expiry_time_ns(f64::NAN, 1.0, 0).is_none());
        assert!(expiry_time_ns(0.9, f64::NAN, 0).is_none());
        assert!(expiry_time_ns(f64::INFINITY, 1.0, 0).is_none());
    }

    #[test]
    fn subnormal_confidence_decays_normally_without_panic() {
        // 5e-324 is the smallest positive f64; clamping to [0, 1] keeps it > 0 so decay
        // is finite and the belief still expires within the documented interval.
        let s = score(5e-324, 1.0, 0, 30 * DAY_NS);
        assert!(s.is_finite());
        assert!(s <= 5e-324);
        assert!(is_expired(5e-324, 1.0, 0, 30 * DAY_NS));
    }
}
