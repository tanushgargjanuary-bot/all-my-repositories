//! Surprise and BALD -- the triggers that turn an anomalous observation into a background
//! investigation DAG (§3.7).
//!
//! Two quantities decide whether the system spends a Cedar-authorized tool call on
//! curiosity:
//!
//! * **surprise**, which asks "how unexpected was this observation?"
//! * **BALD**, which asks "which cheap question would teach me the most?"
//!
//! They are deliberately separate. Surprise answers *whether* to investigate; BALD answers
//! *what* to investigate. Conflating them is how a system ends up either permanently
//! curious (surprise used as a priority, so a single shock re-ranks every query forever) or
//! permanently passive (BALD computed only when surprise is high, so the query vocabulary
//! is never refreshed).

use crate::epistemic::beta::BetaPosterior;
use serde::{Deserialize, Serialize};

/// §3.7: "`surprise > 2.5` (roughly: an observation less than ~8% likely under the current
/// belief)".
///
/// Kept as a named constant because two places must agree on it: the engine that spawns the
/// investigation, and gate 1 that asserts the spawn happened. A literal `2.5` in both is
/// how a gate and its subject drift apart.
pub const SURPRISE_THRESHOLD: f64 = 2.5;

/// `-ln P(observation | belief)`.
///
/// Defined as a free function rather than a method so it is obvious at the call site that
/// the belief is not mutated by the measurement. Measuring surprise and then discarding the
/// observation is a legitimate sequence (an investigation may decide the observation was
/// noise), so it must not be fused with the update.
pub fn surprise(posterior: &BetaPosterior, observation_agrees: bool) -> f64 {
    // An un-measurable surprise is NOT a large surprise.
    //
    // An earlier version returned `f64::INFINITY` here on the reasoning that "the safe
    // direction is to investigate". That was backwards, and it was a reachable fail-open:
    // `BetaPosterior`'s fields were public, so `BetaPosterior { alpha: NaN, beta: 1.0 }`
    // produced `+inf`, and `+inf > 2.5` is `true` -- a corrupted belief row *spawned* a
    // background investigation, spending a Cedar authorization and a tool call on the
    // strength of a value that means "unknown".
    //
    // 0.0 is the fail-closed answer: it cannot exceed the threshold, so no investigation is
    // spawned, and it is a truthful number ("no evidence of surprise") rather than a
    // fabricated maximum. Returning a finite non-triggering value also means a caller that
    // logs or sorts surprises sees something interpretable.
    if !posterior.is_valid() {
        return 0.0;
    }
    let value = -posterior.log_likelihood(observation_agrees);
    if !value.is_finite() || value < 0.0 {
        // `log_likelihood` is bounded above by 0 (it is a log probability), so `-it` is
        // non-negative. Anything else means the arithmetic went wrong; report no surprise
        // rather than an unbounded one.
        return 0.0;
    }
    value
}

/// Does this surprise cross the investigation threshold?
///
/// `NaN` and `inf` are handled explicitly rather than left to comparison semantics.
///
/// Every non-finite surprise is fail-closed: it cannot cross the threshold, so no
/// investigation is spawned on a value that means "unknown" or "unbounded".
pub fn exceeds_threshold(surprise: f64) -> bool {
    // `f64::INFINITY > 2.5` is `true`, so an unchecked comparison would let an infinite
    // surprise fire an investigation -- fail-open, the opposite of what we want. Reject
    // every non-finite value up front: NaN, +inf and -inf all refuse.
    if !surprise.is_finite() {
        return false;
    }
    surprise > SURPRISE_THRESHOLD
}

/// One candidate introspection surface: a cheap, Cedar-authorized query whose answer would
/// discriminate between hypotheses about the world.
///
/// §3.7 names the vocabulary (~20 surfaces: shell history, env vars, config files, taskbar
/// pins, recent files). The vocabulary itself is data, not code: it is supplied by the
/// caller so the same engine serves a test fixture of two queries and a live system of
/// twenty without a code change, and so adding a surface never means editing the BALD
/// implementation.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CandidateQuery {
    /// The §4.5 tool name, e.g. `env.read` or `shell.history.read`.
    pub tool: String,
    /// The resource URI the query would touch, e.g. `env://EDITOR`.
    pub resource: String,
}

impl CandidateQuery {
    pub fn new(tool: impl Into<String>, resource: impl Into<String>) -> Self {
        Self {
            tool: tool.into(),
            resource: resource.into(),
        }
    }
}

/// Number of bootstrap resamples in the BALD ensemble (§3.7: "5 bootstrap resamples of the
/// belief's Beta posterior").
pub const BALD_ENSEMBLE_SIZE: usize = 5;

/// BALD score for one candidate query: `Var_theta[ P(y = true | q, theta) ]`.
///
/// ## Why variance and not the entropy difference
///
/// §3.7 gives the exact form `H[Y|X] - E_theta[H[Y|X,theta]]` and then an approximation
/// `≈ Var_theta[P(y=true|q,theta)]`. The approximation is used here for two reasons:
///
/// 1. It needs only the posterior mean under each resample, not the full mixture entropy,
///    which keeps the whole computation inside `PairEpEsts`'s sub-millisecond budget.
/// 2. The two agree on their ordering for the Beta-Bernoulli family this system uses, which
///    is all `argmax` needs. The candidate with the lowest expected posterior entropy is
///    the one whose resampled means are most spread out.
///
/// `sensitivity` is `P(y = true | q, theta)` for this query: how strongly this query's
/// answer depends on the belief being true. A query that returns the same answer either way
/// carries no information and must score 0 regardless of the posterior's spread -- that is
/// the property that makes BALD prefer "what editor does the user launch" over "what is the
/// hostname" when the uncertainty is about the user's editor.
pub fn bald_score(
    _posterior: &BetaPosterior,
    sensitivity: f64,
    ensemble: &[BetaPosterior],
) -> f64 {
    ensemble_spread(sensitivity, ensemble).powi(2) / MAX_PROBABILITY_VARIANCE
}

/// Standard deviation of `P(y = true | q, theta)` across the ensemble.
///
/// This is the interpretable quantity behind BALD: "asking this question would move the
/// probability of the belief by about this much". It is a probability spread, so a value of
/// 0.05 means 5 percentage points. [`MIN_ACTIONABLE_SPREAD`] is expressed in these units
/// rather than in units of a normalised score, because a threshold on an invented scale
/// cannot be reasoned about by a reader.
pub fn ensemble_spread(sensitivity: f64, ensemble: &[BetaPosterior]) -> f64 {
    if ensemble.is_empty() {
        return 0.0;
    }
    // An invalid resample makes the whole spread meaningless. Returning 0.0 is the
    // fail-closed answer: it fails the `>= MIN_ACTIONABLE_SPREAD` test downstream.
    if ensemble.iter().any(|resample| !resample.is_valid()) {
        return 0.0;
    }
    if !sensitivity.is_finite() {
        return 0.0;
    }
    let sensitivity = sensitivity.clamp(0.0, 1.0);
    let probabilities: Vec<f64> = ensemble
        .iter()
        .map(|resample| (resample.mean() * sensitivity).clamp(0.0, 1.0))
        .collect();
    let count = probabilities.len() as f64;
    let mean = probabilities.iter().sum::<f64>() / count;
    // Population variance. Dividing by `n` rather than `n-1` is deliberate: this is the
    // spread of the resampled distribution itself, not an unbiased estimate of a population
    // parameter, and with n = 5 the difference between the two is 25%.
    let variance = probabilities
        .iter()
        .map(|value| (value - mean) * (value - mean))
        .sum::<f64>()
        / count;
    variance.sqrt()
}

/// The largest variance a `[0,1]`-valued random variable can have (the degenerate two-point
/// limit at 0 and 1). Used to put [`bald_score`] on a `[0,1]` scale so the number in the
/// rationale is comparable across beliefs instead of scaling with the posterior's width.
const MAX_PROBABILITY_VARIANCE: f64 = 0.25;

/// How much a query must move the probability of the belief before it is worth a tool call.
///
/// Two percentage points. Below this the investigation would spend a Cedar authorization and
/// a worker round trip to distinguish a belief from itself: at confidence 0.999 no query can
/// move the posterior by as much as 1%, so nothing is spawned. This is the rule that keeps
/// the system from being permanently curious about things it has already settled -- without
/// it, `bald_score` is always strictly positive and every observation spawns.
///
/// The number is a cost judgement, not a mathematical constant, which is why it is named and
/// documented rather than inlined: the only defensible way to change it is to argue about the
/// cost of a tool call, not to make a failing test pass.
pub const MIN_ACTIONABLE_SPREAD: f64 = 0.02;

/// **The window in which a contradiction actually spawns an investigation.**
///
/// Two independent conditions must both hold, and they pull in opposite directions:
///
/// | Condition | Requires |
/// |---|---|
/// | `surprise > 2.5` | confidence **> 0.9179** (a settled belief is not surprised) |
/// | spread `>= 0.02` | confidence **< ~0.98** (a settled belief cannot be moved) |
///
/// So an investigation fires for beliefs in roughly **0.918 <= confidence < 0.98**. Outside
/// that band nothing happens, and both silences are correct:
///
/// * Below 0.918, the contradiction is not surprising. P(false) = 1 - confidence is more than
///   8%, which is an ordinary disagreement, not a shock.
/// * Above ~0.98, the contradiction is astonishing but no cheap query can resolve it: the
///   posterior is so concentrated that even a perfect answer moves it by less than 2%. The
///   right response there is to *let the posterior absorb the contradiction over repeated
///   observations*, not to spend a tool call.
///
/// Anyone writing gate 1 must seed the contradicted belief inside this window -- 0.95 is the
/// natural choice. A belief seeded at 0.9 fails on surprise (2.303); one seeded at 0.99 fails
/// on spread. Neither failure is a bug, and a gate that reports one as a bug will be "fixed"
/// by disabling the check that caught it.
pub const ACTIONABLE_MIN_CONFIDENCE: f64 = 0.9179;

/// Upper end of [`ACTIONABLE_MIN_CONFIDENCE`]'s window: above this, BALD is too weak to act.
pub const ACTIONABLE_MAX_CONFIDENCE: f64 = 0.98;

/// Build the ensemble by bootstrap-resampling the posterior's pseudo-counts.
///
/// §3.7: "the ensemble is 5 bootstrap resamples of the belief's Beta posterior". A bootstrap
/// here means: treat the `alpha + beta` pseudo-observations as the sample, draw
/// `alpha + beta` of them with replacement, and refit. For a Beta posterior that refit has a
/// closed form -- the resampled counts are Binomial(n, mean) -- and no actual sampling is
/// needed to get a *representative* spread, so the resamples are placed deterministically at
/// the ensemble quantiles of that Binomial. That is what makes the computation reproducible:
/// two evaluations of the same belief produce the same BALD score, so gate 1 is not flaky and
/// an investigation decision can be replayed from the event log.
///
/// A randomised bootstrap would be defensible, but a system whose curiosity is
/// non-deterministic cannot be audited -- the same event would sometimes spawn an
/// investigation and sometimes not.
pub fn bootstrap_ensemble(posterior: &BetaPosterior) -> Vec<BetaPosterior> {
    // An empty ensemble makes every BALD score 0, so nothing is spawned. That is the
    // fail-closed outcome for a posterior we cannot do arithmetic on.
    if !posterior.is_valid() {
        return Vec::new();
    }
    let (alpha, beta) = posterior.parts();
    let total = alpha + beta;
    let mean = posterior.mean();
    // Spread of a resampled count, in units of proportion-of-observations.
    let resample_sd = (mean * (1.0 - mean) / total.max(1.0)).sqrt();

    // The ensemble sits at these multiples of the resampling standard deviation. Chosen to be
    // symmetric so the ensemble mean equals the posterior mean -- an asymmetric ensemble
    // would bias every BALD score upward.
    const OFFSETS: [f64; BALD_ENSEMBLE_SIZE] = [-1.28, -0.52, 0.0, 0.52, 1.28];

    // Clamp the *deviation* rather than the mean. Clamping the mean saturates the upper
    // resamples of a confident belief while the lower ones stay free, which drags the
    // ensemble mean below the posterior mean and biases every BALD score upward. Clamping
    // the deviation symmetrically preserves E[ensemble] = posterior mean by construction.
    let max_deviation = (mean - MIN_MEAN).min(MAX_MEAN - mean).max(0.0);

    OFFSETS
        .iter()
        .map(|offset| {
            let deviation = (offset * resample_sd).clamp(-max_deviation, max_deviation);
            let resampled_mean = mean + deviation;
            // Re-express the resampled proportion as pseudo-counts on the same total, so the
            // resample differs from the posterior only in its mean and not in its weight.
            // `from_parts` rejects anything the clamp arithmetic could still produce; a
            // filtered-out resample shortens the ensemble, which only lowers every score.
            BetaPosterior::from_parts(
                (resampled_mean * total).max(MIN_PSEUDO_COUNT),
                ((1.0 - resampled_mean) * total).max(MIN_PSEUDO_COUNT),
            )
        })
        .flatten()
        .collect()
}

/// Ensemble means are clamped away from 0 and 1 so the resampled posteriors stay valid Betas.
const MIN_MEAN: f64 = 1.0e-4;
const MAX_MEAN: f64 = 1.0 - 1.0e-4;
const MIN_PSEUDO_COUNT: f64 = 1.0e-3;

/// The chosen investigation: which query, and the scores that justified it.
///
/// The rationale string is the one §3.7 puts on the spawned Intent
/// (`"surprise=3.1 on belief X; BALD(q*)=0.42"`), so it is produced here rather than
/// reassembled at the call site where its format could drift from the gate that greps for it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Investigation {
    pub query: CandidateQuery,
    pub bald: f64,
    pub surprise: f64,
    pub belief_id: i64,
    pub rationale: String,
}

impl Investigation {
    /// §3.7's rationale format. Kept in one place so the audit trail and the tests agree.
    pub fn rationale_for(belief_id: i64, surprise: f64, bald: f64) -> String {
        format!("surprise={surprise:.1} on belief {belief_id}; BALD(q*)={bald:.2}")
    }
}

/// Pick the highest-BALD candidate, or `None` if nothing discriminates.
///
/// Ties are broken by the candidate's position in the vocabulary, not by floating-point
/// accident: a stable choice is what makes the spawned DAG reproducible.
pub fn argmax_bald(
    belief_id: i64,
    posterior: &BetaPosterior,
    surprise: f64,
    candidates: &[(CandidateQuery, f64)],
) -> Option<Investigation> {
    let ensemble = bootstrap_ensemble(posterior);
    let mut best: Option<(usize, f64)> = None;
    for (index, (_, sensitivity)) in candidates.iter().enumerate() {
        let score = bald_score(posterior, *sensitivity, &ensemble);
        // `>` rather than `>=` keeps the earliest candidate on a tie.
        if best.map_or(true, |(_, current)| score > current) {
            best = Some((index, score));
        }
    }

    let (index, bald) = best?;
    // A query that cannot move the belief by `MIN_ACTIONABLE_SPREAD` is not worth an
    // authorization. Testing `bald > 0.0` here would be a no-op: the score is a variance, so
    // it is strictly positive for any ensemble that is not perfectly degenerate, and every
    // observation of every settled belief would spawn an investigation.
    if bald <= 0.0 {
        return None;
    }
    // Written as `!(spread >= MIN)` rather than `spread < MIN` on purpose.
    //
    // Every float comparison against NaN is false, so `NaN < MIN` is false and the guard
    // would fall through -- an un-measurable spread would spawn an investigation. Negating
    // the positive comparison makes NaN take the `return None` branch, which is the
    // fail-closed direction, and it costs nothing for ordinary values.
    let spread = ensemble_spread(candidates[index].1, &ensemble);
    if !(spread >= MIN_ACTIONABLE_SPREAD) {
        return None;
    }
    let query = candidates[index].0.clone();
    Some(Investigation {
        rationale: Investigation::rationale_for(belief_id, surprise, bald),
        query,
        bald,
        surprise,
        belief_id,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn vocabulary() -> Vec<(CandidateQuery, f64)> {
        vec![
            (CandidateQuery::new("shell.history.read", "shell://history"), 0.9),
            (CandidateQuery::new("env.read", "env://EDITOR"), 0.35),
            (CandidateQuery::new("env.read", "env://HOSTNAME"), 0.0),
        ]
    }

    #[test]
    fn a_contradiction_only_fires_above_the_critical_confidence() {
        // Measured, not assumed. surprise = -ln(1 - confidence), so 2.5 is crossed at
        // confidence > 1 - e^-2.5 = 0.9179. This test exists because the first draft
        // asserted that 0.9 fires -- it does not (2.303), and that draft would have failed
        // against correct code. Coding the boundary here means the next reader inherits the
        // measurement instead of the guess.
        let below = BetaPosterior::from_confidence(0.917);
        assert!(
            !exceeds_threshold(surprise(&below, false)),
            "0.917 is below the critical confidence and must not fire"
        );

        let above = BetaPosterior::from_confidence(0.95);
        let value = surprise(&above, false);
        assert!(
            exceeds_threshold(value),
            "a 0.95 belief contradicted must fire; surprise was {value}"
        );

        let gate = BetaPosterior::from_confidence(
            crate::epistemic::beta::CRITICAL_CONTRADICTION_CONFIDENCE + 0.001,
        );
        assert!(exceeds_threshold(surprise(&gate, false)));
    }

    #[test]
    fn each_successive_contradiction_is_less_surprising() {
        // Surprise peaks on the first disagreement, so an investigation must be spawned
        // promptly: the evidence justifying it decays as the belief absorbs contradictions.
        let mut posterior = BetaPosterior::from_confidence(0.95);
        let mut last = surprise(&posterior, false);
        assert!(exceeds_threshold(last));
        for step in 1..4 {
            posterior.observe_contradicting();
            let current = surprise(&posterior, false);
            assert!(
                current < last,
                "contradiction {step} was more surprising than the previous one"
            );
            last = current;
        }
    }

    #[test]
    fn an_expected_observation_is_not_surprising() {
        let posterior = BetaPosterior::from_confidence(0.9);
        let value = surprise(&posterior, true);
        assert!(!exceeds_threshold(value), "an agreeing observation must not trigger");
        assert!(value < 0.2, "expected a small surprise, got {value}");
    }

    #[test]
    fn surprise_and_threshold_agree_at_the_boundary() {
        // -ln(p) = 2.5 at p = e^-2.5 = 0.0821. Construct a posterior whose contradicting
        // probability is exactly that and check the threshold is not crossed (strict `>`).
        let probability = (-SURPRISE_THRESHOLD).exp();
        let alpha = 1.0 - probability;
        let posterior = BetaPosterior::from_parts(alpha, probability)
            .expect("the boundary pseudo-counts must be valid");
        let value = surprise(&posterior, false);
        assert!((value - SURPRISE_THRESHOLD).abs() < 1e-9, "got {value}");
        assert!(!exceeds_threshold(value), "the comparison is strict");
    }

    #[test]
    fn bald_prefers_the_query_that_discriminates() {
        let posterior = BetaPosterior::from_confidence(0.5);
        let chosen = argmax_bald(7, &posterior, 3.0, &vocabulary())
            .expect("a near-maximally-uncertain belief must yield an investigation");
        assert_eq!(
            chosen.query.tool, "shell.history.read",
            "BALD must prefer the high-sensitivity query over one that cannot discriminate"
        );
    }

    #[test]
    fn a_query_with_no_sensitivity_scores_zero() {
        let posterior = BetaPosterior::from_confidence(0.5);
        let ensemble = bootstrap_ensemble(&posterior);
        assert_eq!(bald_score(&posterior, 0.0, &ensemble), 0.0);
    }

    #[test]
    fn the_actionable_window_is_where_the_gate_must_seed_its_belief() {
        // Both edges, measured. This test is the contract gate 1 depends on: seed inside the
        // window and an investigation is spawned; seed outside and it is not, for a reason
        // that is visible in the failure message rather than mysterious.
        let vocabulary = vocabulary();
        let seed = |confidence: f64| {
            let posterior = BetaPosterior::from_confidence(confidence);
            let value = surprise(&posterior, false);
            if !exceeds_threshold(value) {
                return None;
            }
            argmax_bald(1, &posterior, value, &vocabulary)
        };

        assert!(
            seed(0.95).is_some(),
            "confidence 0.95 is inside the actionable window and must spawn"
        );
        assert!(
            seed(0.90).is_none(),
            "confidence 0.90 contradicts with surprise 2.303, below the threshold"
        );
        assert!(
            seed(0.99).is_none(),
            "confidence 0.99 is surprised but too settled for any query to resolve"
        );
    }

    #[test]
    fn a_settled_belief_spawns_nothing() {
        // Confidence 0.999: the posterior is so concentrated that no query can reduce
        // uncertainty. Spawning here would burn an authorization on every observation.
        let posterior = BetaPosterior::from_confidence(0.999);
        assert!(
            argmax_bald(1, &posterior, 0.1, &vocabulary()).is_none(),
            "a settled belief must not spawn an investigation"
        );
    }

    #[test]
    fn bald_is_deterministic() {
        // Curiosity must be replayable: the same (belief, observation) pair has to produce
        // the same investigation, or the event log cannot be audited.
        let posterior = BetaPosterior::from_confidence(0.4);
        let first = argmax_bald(3, &posterior, 3.2, &vocabulary());
        let second = argmax_bald(3, &posterior, 3.2, &vocabulary());
        assert_eq!(first, second);
    }

    #[test]
    fn ties_resolve_to_the_first_candidate() {
        let posterior = BetaPosterior::from_confidence(0.5);
        let candidates = vec![
            (CandidateQuery::new("env.read", "env://A"), 0.5),
            (CandidateQuery::new("env.read", "env://B"), 0.5),
        ];
        let chosen = argmax_bald(1, &posterior, 3.0, &candidates).expect("an investigation");
        assert_eq!(chosen.query.resource, "env://A");
    }

    #[test]
    fn the_ensemble_is_symmetric_about_the_posterior_mean() {
        let posterior = BetaPosterior::from_confidence(0.7);
        let ensemble = bootstrap_ensemble(&posterior);
        assert_eq!(ensemble.len(), BALD_ENSEMBLE_SIZE);
        let ensemble_mean: f64 =
            ensemble.iter().map(|resample| resample.mean()).sum::<f64>() / ensemble.len() as f64;
        assert!(
            (ensemble_mean - posterior.mean()).abs() < 1e-6,
            "an asymmetric ensemble biases every BALD score: {ensemble_mean} vs {}",
            posterior.mean()
        );
    }

    #[test]
    fn rationale_matches_the_format_the_blueprint_shows() {
        // §3.7: rationale = "surprise=3.1 on belief X; BALD(q*)=0.42"
        let rationale = Investigation::rationale_for(42, std::f64::consts::PI, 0.421);
        assert_eq!(rationale, "surprise=3.1 on belief 42; BALD(q*)=0.42");
    }

    #[test]
    fn empty_vocabulary_yields_no_investigation() {
        let posterior = BetaPosterior::from_confidence(0.5);
        assert!(argmax_bald(1, &posterior, 9.0, &[]).is_none());
    }
}

#[cfg(test)]
mod adversarial_extremes {
    //! Mathematical extremes for the epistemic engine (§3.7): NaN, infinities, subnormals.
    //!
    //! The property: the math must fail-closed. A non-finite belief must never spawn an
    //! investigation, never produce a non-finite BALD score, and never hang.

    use super::*;
    use crate::epistemic::spawner::should_investigate;

    #[test]
    fn surprise_on_a_serialised_nan_posterior_is_zero_not_infinity() {
        // A posterior can arrive from a serialised frame (Deserialize bypasses from_parts).
        // {"alpha": NaN, "beta": 1.0} must yield surprise == 0.0, never +inf.
        // serde_json cannot parse the NaN literal, so we build the corrupt posterior
        // directly through the test-only unchecked constructor -- that is exactly the
        // state a tampered SQLite row would leave the struct in.
        let posterior: BetaPosterior = BetaPosterior::from_parts_unchecked(f64::NAN, 1.0);
        assert!(!posterior.is_valid());
        assert_eq!(surprise(&posterior, false), 0.0);
        assert!(!exceeds_threshold(surprise(&posterior, true)));
    }

    #[test]
    fn surprise_and_threshold_are_fail_closed_for_non_finite_values() {
        assert!(!exceeds_threshold(f64::NAN));
        assert!(!exceeds_threshold(f64::INFINITY));
        assert!(!exceeds_threshold(f64::NEG_INFINITY));
        assert!(!should_investigate(f64::NAN));
        assert!(!should_investigate(f64::INFINITY));
        assert!(!should_investigate(f64::NEG_INFINITY));
        // A genuine surprise still fires.
        assert!(should_investigate(3.0));
        assert!(exceeds_threshold(3.0));
    }

    #[test]
    fn bootstrap_ensemble_never_panics_on_extreme_confidence() {
        for confidence in [
            f64::NAN,
            f64::INFINITY,
            f64::NEG_INFINITY,
            5e-324, // smallest positive subnormal
            0.0,
            1.0,
        ] {
            let posterior = BetaPosterior::from_confidence(confidence);
            let ensemble = bootstrap_ensemble(&posterior);
            let spread = ensemble_spread(0.5, &ensemble);
            assert!(
                spread.is_finite(),
                "ensemble_spread for conf={confidence} = {spread} must be finite"
            );
            let score = bald_score(&posterior, 0.5, &ensemble);
            assert!(
                score.is_finite(),
                "bald_score for conf={confidence} = {score} must be finite"
            );
        }
    }

    #[test]
    fn an_invalid_posterior_spawns_nothing() {
        let posterior: BetaPosterior = BetaPosterior::from_parts_unchecked(f64::NAN, 1.0);
        let ensemble = bootstrap_ensemble(&posterior);
        assert!(
            ensemble.is_empty(),
            "an invalid posterior yields an empty ensemble, not a NaN BALD"
        );
        assert_eq!(ensemble_spread(0.5, &ensemble), 0.0);
        assert_eq!(bald_score(&posterior, 0.5, &ensemble), 0.0);
    }
}
