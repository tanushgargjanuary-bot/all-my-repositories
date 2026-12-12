//! Beta posterior for one belief (§3.7 "generative model").
//!
//! §3.7 fixes the mapping from the stored `confidence` to a Beta distribution:
//!
//! ```text
//! P(true) ~ Beta(alpha, beta)   with alpha = confidence * 10, beta = (1 - confidence) * 10
//! ```
//!
//! Observations that agree with the belief increment `alpha`; observations that disagree
//! increment `beta`. Everything else in Phase 3 (surprise, BALD, the confidence update) is
//! derived from this one posterior, so the arithmetic here is the load-bearing part.
//!
//! ## Why not the `statrs` crate
//!
//! Only three functions are needed -- the log-beta function, the posterior mean, and the
//! posterior variance. `statrs` would pull a large dependency tree for that, and the task
//! authorises no new dependencies. The log-gamma implementation below is the standard
//! Lanczos approximation, accurate to ~1e-10 over the range this code uses (arguments in
//! `[1, 1e6)`, which is what `confidence * 10 + observations` can reach).
//!
//! ## Numerical care
//!
//! `surprise = -log P(observation | belief)` is computed from `ln_beta` rather than by
//! dividing factorials, because `alpha`/`beta` grow without bound as observations
//! accumulate and the naive form underflows to `0.0` and returns `inf` surprise. This is
//! exactly the failure mode that would make gate 1 pass by accident: a `-inf` surprise
//! exceeds the 2.5 threshold for the wrong reason.

use serde::{Deserialize, Serialize};

/// Fixed scale from stored confidence to Beta pseudo-counts: `alpha = confidence * 10`.
///
/// §3.7 names 10 explicitly. It sets the initial "weight" of a belief: a confidence of 0.5
/// is 5 and 5 (worth five observations), which is why a single contradicting observation
/// moves the posterior but does not erase it.
pub const CONFIDENCE_SCALE: f64 = 10.0;

/// Observations may not grow the pseudo-counts without bound.
///
/// After ~1e6 consistent observations `alpha` exceeds 1e7 and `ln_beta` starts losing
/// precision in `f64`. Capping keeps the posterior well-conditioned while leaving it
/// arbitrarily confident: at the cap, the mean is still within 1e-6 of 1.0, which is below
/// the confidence resolution the rest of the system stores (`REAL` in SQLite).
pub const MAX_PSEUDO_COUNT: f64 = 1.0e7;

/// A Beta posterior over "this belief is true".
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct BetaPosterior {
    /// Private. A public field let any caller -- including the memory worker decoding a row
    /// straight out of SQLite -- construct `BetaPosterior { alpha: f64::NAN, beta: 1.0 }` and
    /// bypass every floor and clamp in [`BetaPosterior::from_confidence`]. Measured
    /// consequence: `mean()` becomes NaN, `surprise()` becomes `+inf`, and `+inf > 2.5` is
    /// `true`, so a corrupted row *triggered* a background investigation. Fail-open, from a
    /// struct that was supposed to be the numeric core of the safety story.
    ///
    /// `from_parts` performs the validation that the field access used to skip.
    alpha: f64,
    /// Private for the same reason. See `alpha`.
    beta: f64,
}

impl BetaPosterior {
    /// Build the posterior §3.7 specifies for a stored `confidence`.
    ///
    /// `confidence` is clamped to `[0, 1]`: the SQLite CHECK constraint already enforces
    /// that, but this function is also called with freshly computed values that have been
    /// through floating-point arithmetic, so a value of `1.0000000000000002` must not
    /// produce a negative `beta`.
    pub fn from_confidence(confidence: f64) -> Self {
        let confidence = confidence.clamp(0.0, 1.0);
        // The floor keeps both parameters strictly positive: Beta(0, b) is not a valid
        // distribution and its log-density is undefined. A belief at confidence 1.0 still
        // needs a non-zero beta or the first contradicting observation produces a NaN.
        let alpha = (confidence * CONFIDENCE_SCALE).max(MIN_PSEUDO_COUNT);
        let beta = ((1.0 - confidence) * CONFIDENCE_SCALE).max(MIN_PSEUDO_COUNT);
        Self { alpha, beta }
    }

    /// Build a posterior from explicit pseudo-counts, rejecting values that cannot describe a
    /// distribution.
    ///
    /// This is the only way to construct a `BetaPosterior` other than
    /// [`BetaPosterior::from_confidence`], and it is where the invariants that the private
    /// fields exist to protect are enforced: both parameters finite and strictly positive.
    ///
    /// `None` for NaN, infinities, zero and negatives. The old public fields made every one of
    /// those constructible, and the resulting NaN propagated into `surprise()` as `+inf`,
    /// which the investigation trigger reads as "extremely surprising" -- the exact opposite of
    /// fail-closed.
    pub fn from_parts(alpha: f64, beta: f64) -> Option<Self> {
        if !alpha.is_finite() || !beta.is_finite() {
            return None;
        }
        if alpha <= 0.0 || beta <= 0.0 {
            return None;
        }
        Some(Self { alpha, beta })
    }

    /// Test-only escape hatch: build a `BetaPosterior` without validating its pseudo-counts.
    ///
    /// `from_parts` rejects NaN/infinity/zero/negative, which is exactly the protection we
    /// want in production. But the adversarial tests need to prove the system survives a
    /// posterior that *already* holds a corrupt value -- e.g. one decoded straight out of a
    /// SQLite row whose `crypto_key_id`/confidence was tampered with, where construction
    /// validation can't help. `Deserialize` bypasses `from_parts`, so a corrupt serialised
    /// posterior is the realistic path; this constructor lets the tests simulate it without
    /// weakening the production guard.
    #[cfg(test)]
    pub fn from_parts_unchecked(alpha: f64, beta: f64) -> Self {
        Self { alpha, beta }
    }

    /// The raw pseudo-counts, for persistence and for tests that need to assert on them.
    ///
    /// Getters rather than public fields: reading is safe, constructing is not.
    pub fn parts(&self) -> (f64, f64) {
        (self.alpha, self.beta)
    }

    /// Can this posterior produce meaningful arithmetic?
    ///
    /// Checked **at the point of use** as well as at construction, because a `BetaPosterior`
    /// can also arrive from a serialised frame (`Deserialize` bypasses `from_parts`), so
    /// construction-time validation alone would be incomplete.
    pub fn is_valid(&self) -> bool {
        self.alpha.is_finite()
            && self.beta.is_finite()
            && self.alpha > 0.0
            && self.beta > 0.0
    }

    /// The posterior mean, which is what gets written back to `beliefs.confidence`.
    pub fn mean(&self) -> f64 {
        self.alpha / (self.alpha + self.beta)
    }

    /// The posterior variance, used by the BALD ensemble spread (§3.7).
    pub fn variance(&self) -> f64 {
        let sum = self.alpha + self.beta;
        (self.alpha * self.beta) / (sum * sum * (sum + 1.0))
    }

    /// Posterior variance under a different pseudo-count pair, without mutating `self`.
    ///
    /// The BALD ensemble needs the variance of resampled posteriors, so it must not have to
    /// clone-then-mutate a struct for each of the five resamples.
    pub fn variance_with(&self, alpha: f64, beta: f64) -> f64 {
        let sum = alpha + beta;
        (alpha * beta) / (sum * sum * (sum + 1.0))
    }

    /// Record an observation that *agrees* with the belief: `alpha += 1`.
    pub fn observe_agreeing(&mut self) {
        self.alpha = (self.alpha + 1.0).min(MAX_PSEUDO_COUNT);
    }

    /// Record an observation that *disagrees* with the belief: `beta += 1`.
    pub fn observe_contradicting(&mut self) {
        self.beta = (self.beta + 1.0).min(MAX_PSEUDO_COUNT);
    }

    /// `ln P(observation | belief)` -- the log-likelihood §3.7's surprise is built from.
    ///
    /// For a Beta(alpha, beta) prior and a single Bernoulli observation the posterior
    /// predictive probability that the next observation is `true` is the posterior mean,
    /// and the synthetic likelihood §3.7 asks for is that same quantity:
    ///
    /// ```text
    /// P(observation = true  | belief) = alpha / (alpha + beta)
    /// P(observation = false | belief) = beta  / (alpha + beta)
    /// ```
    ///
    /// Returned in log space so `surprise = -log_likelihood` cannot overflow for a very
    /// confident belief. The prior pseudo-counts make both probabilities strictly positive,
    /// so this never returns `-inf` -- which matters, because `-inf` would produce an
    /// infinite surprise and trigger an investigation on every observation.
    pub fn log_likelihood(&self, observation_agrees: bool) -> f64 {
        let (numerator, denominator) = if observation_agrees {
            (self.alpha, self.alpha + self.beta)
        } else {
            (self.beta, self.alpha + self.beta)
        };
        (numerator / denominator).ln()
    }
}

/// Pseudo-count floor: Beta(alpha, beta) requires both strictly positive.
const MIN_PSEUDO_COUNT: f64 = 1.0e-3;

/// The confidence above which a *single* contradiction crosses the §3.7 surprise threshold.
///
/// Derived, not chosen. `alpha/(alpha+beta)` reduces to `confidence`, so the contradicting
/// probability is exactly `1 - confidence` and
///
/// ```text
/// surprise = -ln(1 - confidence) > 2.5   <=>   confidence > 1 - e^-2.5 = 0.9179
/// ```
///
/// `CONFIDENCE_SCALE` cancels out entirely: it sets how fast the posterior moves under
/// repeated observation, not how surprising the first contradiction is.
///
/// This is worth naming because it decides whether gate 1 passes or the system never
/// investigates at all. A belief at the seemingly-high confidence of 0.9 contradicts with
/// surprise 2.303 -- below the threshold. Gate 1's scenario ("preferred_editor=vscode
/// contradicted by an nvim launch") therefore needs a seeded belief above 0.9179; at 0.9 no
/// investigation is spawned, and the correct conclusion is that the threshold is doing its
/// job, not that the engine is broken.
///
/// Accumulation does not rescue a weaker belief: each contradiction raises `beta`, so the
/// second contradiction is *less* surprising than the first (2.303 -> 1.705 at confidence
/// 0.9). Surprise is maximised on the first disagreement.
pub const CRITICAL_CONTRADICTION_CONFIDENCE: f64 = 0.917_915;

/// `ln B(a, b) = ln Gamma(a) + ln Gamma(b) - ln Gamma(a + b)`.
///
/// Exposed because the BALD ensemble and the diagnostic tooling both need it, and
/// duplicating a Lanczos implementation in two crates is how the two drift apart.
pub fn ln_beta(a: f64, b: f64) -> f64 {
    ln_gamma(a) + ln_gamma(b) - ln_gamma(a + b)
}

/// `ln Gamma(x)` by the Lanczos approximation (g = 7, n = 9).
///
/// Reflection is applied for `x < 0.5` so the series is only ever evaluated where it is
/// accurate. The coefficients are the classic g=7 set; they give ~15 significant digits for
/// the argument range this crate uses.
pub fn ln_gamma(x: f64) -> f64 {
    const G: f64 = 7.0;
    const C: [f64; 9] = [
        0.999_999_999_999_809_9,
        676.520_368_121_885_1,
        -1_259.139_216_722_402_8,
        771.323_428_777_653_1,
        -176.615_029_162_140_6,
        12.507_343_278_686_905,
        -0.138_571_095_265_720_12,
        9.984_369_578_019_572e-6,
        1.505_632_735_149_311_6e-7,
    ];

    if x < 0.5 {
        // Gamma(x) * Gamma(1 - x) = pi / sin(pi x)
        return (std::f64::consts::PI / (std::f64::consts::PI * x).sin()).ln() - ln_gamma(1.0 - x);
    }

    let x = x - 1.0;
    let mut sum = C[0];
    for (index, coefficient) in C.iter().enumerate().skip(1) {
        sum += coefficient / (x + index as f64);
    }
    let t = x + G + 0.5;
    0.5 * (2.0 * std::f64::consts::PI).ln() + (x + 0.5) * t.ln() - t + sum.ln()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(left: f64, right: f64, tolerance: f64) -> bool {
        (left - right).abs() <= tolerance
    }

    #[test]
    fn ln_gamma_matches_known_factorials() {
        // Gamma(n) = (n-1)! for integer n. These are exact reference values, not computed
        // with the same routine under test.
        assert!(close(ln_gamma(1.0), 0.0, 1e-12));
        assert!(close(ln_gamma(2.0), 0.0, 1e-12));
        assert!(close(ln_gamma(5.0), 24.0f64.ln(), 1e-11), "Gamma(5) = 24");
        assert!(close(ln_gamma(10.0), 362_880.0f64.ln(), 1e-11), "Gamma(10) = 9!");
        assert!(close(ln_gamma(0.5), std::f64::consts::PI.sqrt().ln(), 1e-11));
    }

    #[test]
    fn ln_beta_is_symmetric_and_matches_the_closed_form() {
        // B(2, 3) = Gamma(2)Gamma(3)/Gamma(5) = 1*2/24 = 1/12
        assert!(close(ln_beta(2.0, 3.0), (1.0f64 / 12.0).ln(), 1e-11));
        assert!(close(ln_beta(3.0, 2.0), ln_beta(2.0, 3.0), 1e-12));
    }

    #[test]
    fn confidence_maps_to_the_scale_the_blueprint_names() {
        let posterior = BetaPosterior::from_confidence(0.5);
        assert!(close(posterior.alpha, 5.0, 1e-12));
        assert!(close(posterior.beta, 5.0, 1e-12));
        assert!(close(posterior.mean(), 0.5, 1e-12));

        let confident = BetaPosterior::from_confidence(0.9);
        assert!(close(confident.alpha, 9.0, 1e-12));
        assert!(close(confident.beta, 1.0, 1e-12));
        assert!(close(confident.mean(), 0.9, 1e-12));
    }

    #[test]
    fn extreme_confsions_keep_both_parameters_positive() {
        // Beta(0, b) is not a distribution; if a stored value of exactly 1.0 produced
        // beta = 0 the first contradiction would yield a NaN mean and a NaN surprise,
        // and a NaN surprise fails the `> 2.5` comparison silently -- no investigation
        // would ever be spawned for the most confident belief in the system.
        for confidence in [0.0, 1.0, -0.5, 1.5, f64::EPSILON] {
            let posterior = BetaPosterior::from_confidence(confidence);
            assert!(posterior.alpha > 0.0, "alpha must be positive for {confidence}");
            assert!(posterior.beta > 0.0, "beta must be positive for {confidence}");
            assert!(posterior.mean().is_finite());
            assert!((0.0..=1.0).contains(&posterior.mean()));
        }
    }

    #[test]
    fn observing_moves_the_mean_in_the_right_direction() {
        let mut posterior = BetaPosterior::from_confidence(0.5);
        let before = posterior.mean();
        posterior.observe_agreeing();
        assert!(posterior.mean() > before, "agreement must raise confidence");

        let mut posterior = BetaPosterior::from_confidence(0.5);
        let before = posterior.mean();
        posterior.observe_contradicting();
        assert!(posterior.mean() < before, "contradiction must lower confidence");
    }

    #[test]
    fn pseudo_counts_are_capped_rather_than_overflowing() {
        let mut posterior = BetaPosterior {
            alpha: MAX_PSEUDO_COUNT,
            beta: 1.0,
        };
        posterior.observe_agreeing();
        assert_eq!(posterior.alpha, MAX_PSEUDO_COUNT);
        // Capping must not break the mean: it is still ~1.0, not NaN.
        assert!(posterior.mean().is_finite());
        assert!(posterior.mean() > 0.99);
    }

    #[test]
    fn log_likelihood_never_returns_negative_infinity() {
        // A belief at the extreme of confidence, observed both ways: the prior pseudo-count
        // floor is what keeps this finite. `-inf` would make surprise infinite and spawn an
        // investigation for *every* observation of that belief.
        let mut posterior = BetaPosterior::from_confidence(1.0);
        for _ in 0..50 {
            posterior.observe_agreeing();
        }
        for agrees in [true, false] {
            let value = posterior.log_likelihood(agrees);
            assert!(value.is_finite(), "log-likelihood must be finite, got {value}");
            assert!(value <= 0.0, "a log probability cannot exceed 0");
        }
    }

    #[test]
    fn log_likelihood_of_a_certain_event_is_near_zero() {
        let mut posterior = BetaPosterior::from_confidence(0.5);
        for _ in 0..500 {
            posterior.observe_agreeing();
        }
        // 505 vs 5: agreeing is almost certain, so its log-likelihood is close to 0 and the
        // contradicting one is very negative.
        assert!(posterior.log_likelihood(true) > -0.02);
        assert!(posterior.log_likelihood(false) < -4.0);
    }

    #[test]
    fn the_confidence_scale_cancels_out_of_the_first_contradiction() {
        // P(false) = 1 - confidence regardless of the x10 scaling: a belief is exactly as
        // surprised by its first contradiction as its stated confidence implies, and the
        // scale only governs how fast it moves afterwards. If this ever fails, the surprise
        // gate 1 measures has become a function of a tuning constant.
        use crate::epistemic::bald::surprise;
        for confidence in [0.3, 0.6, 0.95, 0.99] {
            let posterior = BetaPosterior::from_confidence(confidence);
            let expected = -(1.0 - confidence).ln();
            let actual = surprise(&posterior, false);
            assert!(
                (actual - expected).abs() < 1e-9,
                "confidence {confidence}: got {actual}, expected {expected}"
            );
        }
    }

    #[test]
    fn variance_matches_the_beta_closed_form() {
        // Var = ab / ((a+b)^2 (a+b+1)); for Beta(2,2) that is 4 / (16 * 5) = 0.05
        let posterior = BetaPosterior { alpha: 2.0, beta: 2.0 };
        assert!(close(posterior.variance(), 0.05, 1e-12));
        // A more concentrated posterior has smaller variance -- the property BALD relies on.
        let sharp = BetaPosterior { alpha: 20.0, beta: 20.0 };
        assert!(sharp.variance() < posterior.variance());
    }
}
