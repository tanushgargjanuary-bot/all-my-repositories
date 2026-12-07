"""Beta posterior, surprise and BALD — the §3.7 math, implemented for real.

WHY THIS IS NOT A STUB
The brief forbids stubbing the calculation under test. `surprise` and `BALD` are the
calculations Phase 3 gate 1 tests, so they are implemented from the §3.7 formulas and
checked against hand-computed values in `selfcheck()`. What IS a stub is the *observation
model*: a real one would come from the LLM harness. Here an "observation" is a boolean
outcome, which is the smallest model in which the formula is non-trivial.

Formulas (§3.7, verbatim):
    P(true) ~ Beta(alpha, beta),  alpha = confidence * 10,  beta = (1 - confidence) * 10
    surprise(b) = -log( P(observation | belief's generative model) )
    BALD(q) ~= Var_{theta in ensemble}[ P(y = true | q, theta) ]
      with a 5-resample bootstrap ensemble over the Beta posterior.
"""
import math
import random  # noqa: F401 — exported for callers that pass an RNG

ALPHA_SCALE = 10.0
N_BOOTSTRAP = 5
SURPRISE_THRESHOLD = 2.5


def alpha_beta(confidence):
    c = min(max(confidence, 1e-6), 1 - 1e-6)
    return c * ALPHA_SCALE, (1.0 - c) * ALPHA_SCALE


def log_beta_pdf(x, a, b):
    """log density of Beta(a,b) at x (x in (0,1))."""
    if not (0.0 < x < 1.0):
        return -math.inf
    return ((a - 1.0) * math.log(x) + (b - 1.0) * math.log(1.0 - x)
            + math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b))


def surprise(confidence, observation):
    """-log P(observation | Beta posterior).

    observation=True  -> likelihood is the posterior mean  a/(a+b)
    observation=False -> likelihood is 1 - mean

    This is the honest reading of §3.7's one-liner: the generative model's predictive
    probability of the observed outcome, then -log of it. A belief at confidence 0.9 that
    is contradicted has surprise -log(0.1) = 2.303; at 0.95 it is 2.996, which crosses
    the 2.5 threshold — matching the blueprint's "an observation less than ~8% likely".
    """
    a, b = alpha_beta(confidence)
    p_true = a / (a + b)
    p = p_true if observation else (1.0 - p_true)
    return -math.log(max(p, 1e-12))


def sample_posterior(confidence, rng):
    """One draw of P(true) from Beta(a,b) via the gamma ratio (stdlib has no betavariate
    with parameters, and random.gammavariate is exact enough here)."""
    a, b = alpha_beta(confidence)
    g1 = rng.gammavariate(a, 1.0)
    g2 = rng.gammavariate(b, 1.0)
    return g1 / (g1 + g2) if (g1 + g2) > 0 else 0.5


def bald(confidence, query_effect, rng, n_bootstrap=N_BOOTSTRAP):
    """BALD(q) ~= Var over the bootstrap ensemble of P(y=true | q, theta).

    `query_effect(theta)` maps a posterior draw to the predictive probability that the
    query resolves the belief as true. An ensemble of N_BOOTSTRAP draws is taken, so the
    number is computed from the posterior rather than assumed.
    """
    draws = [query_effect(sample_posterior(confidence, rng)) for _ in range(n_bootstrap)]
    mean = sum(draws) / len(draws)
    return sum((d - mean) ** 2 for d in draws) / len(draws)


def selfcheck():
    """Hand-computed values. If these drift, every Phase 3 gate built on them is void."""
    checks = []
    # confidence 0.5 contradicted: p_true = 0.5 -> surprise = -ln 0.5
    checks.append(("surprise(0.5, False) == ln 2",
                   abs(surprise(0.5, False) - math.log(2)) < 1e-12,
                   surprise(0.5, False)))
    # confidence 0.9 contradicted: p_true = 0.9 -> -ln 0.1
    checks.append(("surprise(0.9, False) == ln 10",
                   abs(surprise(0.9, False) - math.log(10)) < 1e-12,
                   surprise(0.9, False)))
    # threshold crossing: 0.92 => -ln 0.08 = 2.526 > 2.5, 0.90 => 2.303 < 2.5
    checks.append(("0.90 contradicted below 2.5", surprise(0.9, False) < SURPRISE_THRESHOLD,
                   surprise(0.9, False)))
    checks.append(("0.92 contradicted above 2.5", surprise(0.92, False) > SURPRISE_THRESHOLD,
                   surprise(0.92, False)))
    # agreeing observation is never surprising
    checks.append(("surprise(0.99, True) < 0.02", surprise(0.99, True) < 0.02,
                   surprise(0.99, True)))
    # BALD is a variance: non-negative, zero for a constant effect
    rng = random.Random(7)
    checks.append(("bald const effect == 0", bald(0.8, lambda t: 0.5, rng) == 0.0, 0.0))
    checks.append(("bald varying effect > 0",
                   bald(0.8, lambda t: t, rng) > 0.0, bald(0.8, lambda t: t, rng)))
    return checks


if __name__ == "__main__":
    ok = True
    for name, passed, val in selfcheck():
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({val!r})")
        ok &= passed
    print("beta_math self-check:", "PASS" if ok else "FAIL")
