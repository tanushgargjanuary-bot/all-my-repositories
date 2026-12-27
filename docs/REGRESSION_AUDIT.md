# Regressive audit — did the deterministic layer make Ultron worse?

Date: 2026-12-27 · Scope: every deterministic addition since the
pre-batch base `483ad43` — the perfect-implementation batch (`692c7c9`:
taxonomy/vacuity/invariant/flake/scan-diff tools, retry shapes,
protected-set checker, partial verdicts, secret corpus, Ledger.verify,
truncated-key) and the symbolic-inference batch (`f51289a`), plus this
audit's own fixes. Question posed by the owner: assess whether adding
deterministic code made Ultron even a little subjectively worse, gave it
a big disadvantage, or made it prone to mistakes.

## Method

1. **Inventory** the deterministic surface (29 files, +4,406 lines at
   `f51289a`; deletions only 36 lines — the batches were additive).
2. **Adversarial probes**: a seeded fuzz over the inference engine
   (determinism, proof validity, monotonicity across 60 random rule
   sets); performance measurements on deep chains and large fact sets;
   edge-case probes of every verdict/escalation boundary.
3. **Objective regression evidence**: suite counts, hunter constants,
   fast-verify, lint and secret gates before vs after.
4. **Subjective assessment** per component (friction, noise, false
   confidence, mistake-proneness), with defects fixed in this audit
   rather than merely listed.

## Objective evidence: no regressions

| Gate | At `483ad43` | Now |
|------|--------------|-----|
| Hub root suite | 598 OK (skipped=7) | **639 OK (skipped=7)** — all pre-existing tests still pass; +41 are new |
| Workers suite | 182 OK (skipped=1) | **228 OK (skipped=1)** |
| Hunter quick | PASS 43,396/0, constants 76 | PASS 43,396/0, constants **76** (unchanged) |
| Jarvis `fast_verify` | PASS 12/12 | PASS 12/12 (434 files parsed) |
| Ruff (CI scope) | clean | clean |
| Secret gate | clean | clean (1,489 files scanned) |

## Defects found by this audit — all fixed and re-gated

1. **Inference was quadratically slow on deep chains (the one big
   disadvantage).** Naive fixpoint re-derivation took **18.45 s** for a
   400-hop chain; plain semi-naive evaluation still truncated wrongly
   at round 250/400 (unindexed joins re-scanning every edge per hop).
   Fixed with bound-argument indexing + most-selective-atom-first join
   ordering: **0.278 s, correct verdict** (66×). A 6,000-fact infer
   went 1.77 s → 0.071 s. Regression test pins a 150-hop chain
   completing well inside budget. Had this shipped unwired-but-slow
   into a runtime path, it would have been a serious latency
   regression; caught here because the engine is not yet wired (below).
2. **Health verdict `pass` with zero critical evidence.** An
   `--only`-style subset of STANDARD checks passed as a healthy run.
   Now absent CRITICALs force `partial` with a `critical_absent`
   receipt. Tests updated to evidence the full critical set.
3. **INFO-tier warns forced `partial` forever** (e.g. `fd_limit` on
   constrained hosts) — chronic crying-wolf. INFO warns are now
   tallied but not verdict-forcing; CRITICAL/STANDARD warns still are.
4. **Truncated inference mislabelled as a coverage gap.** The need
   reason now names budget truncation ("inference truncated by
   budget; …"), so a decider can tell "ran out of budget" from
   "genuinely unknown".
5. **Retry shapes retried permanent failures given as raw HTTP
   statuses** (`"404"` fell into the unknown bucket → 2 attempts).
   Status/synonym aliases (`404`, `http_503`, `validation`, …) now
   normalise to their named classes before lookup.
6. **Taxonomy warnings were alert fatigue**: 33 warnings, 28 of them
   whole storage-internal tables (`beliefs` alone: 14). Storage-only
   tables now report once as info; real drift stands out as
   **10 breaking / 5 warning / 7 info**.

Fuzz verdict (60 seeded random rule sets): zero violations of
determinism, proof validity (every antecedent present, confidences
match weakest-link), or monotonicity — the engine's core invariants
held under adversarial probing, before and after the join rewrite.

## Per-component subjective assessment

| Component | Subjective delta | Biggest disadvantage | Mistake-prone? | Verdict |
|-----------|------------------|----------------------|----------------|---------|
| Inference engine | − initially (perf), now + | weakest-link confidence poisons long chains → over-escalation | low (fuzz-clean, bounded, honest truncation) | keep (fixed) |
| `assess_need` policy | + no silent choices | escalation friction/spend on unknowns; **trusts caller-supplied tier** | medium: a caller passing T0 for everything defeats the policy — governance, not code | keep; R1 below |
| Health partial verdict | + honest partials | chronic-partial risk (tuned: INFO warns excluded) | low after fix #2/#3 | keep |
| Retry shapes | + bounded spend | depends on caller classifying the error (aliases widen the net) | low–medium | keep |
| `taxonomy_drift` | + drift now named/routed | breaking exit-2 must stay unwired until vocabularies are reconciled by design decision | low (pairing verified exact on real tree) | keep, report-only |
| `vacuity_scan` | + caught 4 real fake tests | CI friction is intentional; false-negative class: same-file helpers asserting under non-`assert*` names | low | keep |
| `invariant_map` | + drift alarm | substring matching can false-map via stray mentions | low | keep |
| `flake_score` | 0/+ advisory | thresholds (5 runs / 3 transitions) are stipulated constants | low (advice only, unwired) | keep |
| `scan_diff` | + invalidation receipts | callers including volatile fields (timestamps, `running` flaps) self-inflict changed-noise | low (`LocalModel.to_dict` verified timestamp-free) | keep |
| Protected-set checker | 0 (opt-in) | none observed; 3.1 ms per 20k messages when called, not in hot path | very low | keep |
| Secret patterns (groq/xai/anthropic) | + closed 3 real gaps | over-redaction in logs is the safe direction; zero false positives over 1,489 files | low | keep |
| `Ledger.verify` | + sized loss detection | a "check" flushes pending writes first — documented side effect | low | keep |
| Truncated-key warning | + no corrupt slotting | manual-slot friction on short-but-valid keys (rare; conservative thresholds) | low | keep |

## Residual risks and recommendations

- **R1 — tier governance before any runtime wiring.** `assess_need`
  cannot verify that a caller's T0–T4 tier is honest; tiers must be
  derived from the policy gate / `EffectCommitment`, never chosen by
  the calling code for convenience.
- **R2 — calibrate confidence before wiring.** Weakest-link propagation
  is a heuristic; the metacog Ledger records prediction outcomes and
  can calibrate it. Until then, treat escalations as advisory.
- **R3 — today the subjective UX impact is zero, and that bounds the
  risk honestly:** verified no Jarvis UI/core callers of
  `overall_verdict` / `assess_need` / `InferenceEngine` exist yet.
  The deterministic layer is library + CI gates, not runtime behaviour.
  Wiring it into the planner is the step that needs R1+R2 first.
- **R4 — keep `taxonomy_drift` report-only** until the owner reconciles
  the Outcome/Provenance proto↔SQL vocabularies (10 breaking findings,
  now grouped and routed); then wire it blocking.
- **R5 — do not speculatively widen the vacuity scanner** for the
  helper-assert false-negative class unless a real case appears;
  the allow-marker escape hatch already exists.

## Overall verdict

Objectively, the deterministic layer **did not regress Ultron**: every
pre-existing suite, the hunter oracle (constants still 76, identical
43,396/0), `fast_verify`, lint and the secret gate are identical or
better, across +4,406 additive lines. Subjectively, it changed the
failure mode from *silent* to *noisy-honest*: more named unknowns,
more partials, more receipts — real friction, but bounded, measured,
and tuned where it was chronic. The audit found one big disadvantage
(inference performance) and five smaller honesty/noise defects; all
are fixed with regression tests above. **No component is recommended
for removal.** The largest remaining risk is prospective — wiring
`assess_need` into runtime decisions with uncalibrated confidence and
caller-chosen tiers — which R1/R2 gate.


## Post-audit hardening addendum (2026-12-27, same day)

R1/R2 from the recommendations above were partially closed without
removing anything: tiers now parse fail-closed from effectuation-tier
labels (`parse_tier_label` / `assess_need_for_tier_label`); stated
confidence can be calibrated against measured reliability buckets at
assessment time (`apply_calibration`, receipt carries raw + calibrated
values); `summarize_needs()` makes escalation friction measurable; and
the audit fuzz is now a permanent seeded test with a tightened
deep-chain step bound (measured 22,802 examinations at 150 hops).
Still open, unchanged: runtime wiring (needs the parser track and
shadow-mode data first) and per-fact confidence calibration during
propagation (assessment-time calibration only, for now).

Current gates after the hardening: Hub root suite 639 OK (skipped=7);
workers suite 238 OK (skipped=1); Jarvis fresh-clone `fast_verify`
PASS 12/12 and hunter quick PASS 43,396/0 with the regenerated patch
(35 files, +4,384/−155 vs `1d49117`); Ruff (CI scope) and the secret
gate (1,490 files) clean.

