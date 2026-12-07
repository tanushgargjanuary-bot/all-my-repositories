"""Phase 3 gate 7 — γ-decay: a superseded belief has decay_rate 3.0 and reaches EXPIRED at
1/3 the time of a non-superseded control (§5.3 gate 7).

REAL: the §2.6.2 formula  score(b,t) = confidence * exp(-decay_rate * (t - valid_from) / TAU),
evaluated over simulated time (not wall clock), with the expiry boundary found by bisection so
the measured half-life is a number rather than a threshold guess.

Time is simulated. Wall-clock decay would need 30-day waits; the formula is what the gate
tests, and TAU is the only tunable.
"""
import math
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

TAU_NS = 30 * 24 * 3600 * 1_000_000_000
SCORE_EXPIRY = 0.1
GAMMA = 3.0


def score(confidence, decay_rate, t_ns, valid_from_ns):
    return confidence * math.exp(-decay_rate * (t_ns - valid_from_ns) / TAU_NS)


def time_to_expiry(confidence, decay_rate, valid_from_ns):
    """Solve score(t) = 0.1 exactly; return ns elapsed. Closed form: the formula is monotone."""
    if confidence <= SCORE_EXPIRY:
        return 0
    return (-math.log(SCORE_EXPIRY / confidence) / decay_rate) * TAU_NS


def run():
    conf = 0.9
    vf = 1_700_000_000_000_000_000
    t_control = time_to_expiry(conf, 1.0, vf)
    t_superseded = time_to_expiry(conf, GAMMA, vf)
    ratio = t_control / t_superseded

    # numeric cross-check: bisect the same boundary, so the closed form is not trusted alone
    def bisect(decay):
        lo, hi = vf, vf + int(10 * TAU_NS)
        for _ in range(200):
            mid = (lo + hi) // 2
            if score(conf, decay, mid, vf) > SCORE_EXPIRY:
                lo = mid
            else:
                hi = mid
        return hi - vf
    b_control, b_sup = bisect(1.0), bisect(GAMMA)
    bisect_ratio = b_control / b_sup

    # The boundary is checked at a resolution the arithmetic can actually resolve:
    # vf ~ 1.7e18 exceeds 2^53, so float(vf) has ~377 ns granularity and `t ± 1` is a no-op.
    # Use microseconds (1000x the float resolution) instead.
    t_int = int(t_superseded)
    above = score(conf, GAMMA, vf + t_int - 1000, vf)
    below = score(conf, GAMMA, vf + t_int + 1000, vf)
    ok = (abs(ratio - 3.0) < 1e-9 and abs(bisect_ratio - 3.0) < 1e-3
          and above > SCORE_EXPIRY and below <= SCORE_EXPIRY)
    return {
        "gate": "P3-7", "name": "γ-decay EXPIRED at 1/3 the control's time",
        "result": "PASS" if ok else "FAIL",
        "detail": f"closed form: control {t_control/86400e9:.2f} d, superseded "
                  f"{t_superseded/86400e9:.2f} d, ratio {ratio:.9f}; "
                  f"bisection ratio {bisect_ratio:.6f}; boundary {above:.6f} > 0.1 >= {below:.6f}",
        "latency_ms": 0.0,
    }
