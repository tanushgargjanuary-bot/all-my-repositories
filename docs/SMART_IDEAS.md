# SMART — a working definition, a rubric, and ideas scored against it

*2026-12-27. Prompted by the paste-any-key onboarding (`providers/key_detect.py`
in the Jarvis delta patch): why was that feature "smart", and how would we
know before building the next one? This document runs the definition through
several rounds of define → rubric → assess → critique, keeps only what
survived, then scores a batch of further ideas against the converged rubric.
It ends with the assembly question, judged by the same rubric.*

Scores in this document are structured judgement, not measurements. Where an
axis claims measurability, the metric is named. Where a fact about the
codebase is asserted, it was checked in the tree (file/line given).

---

## Round 1 — "smart = does things automatically, without being asked"

Rubric v1: automatic (yes/no). The paste-any-key feature passes.

**Critique.** Automation is not intelligence. A dialog that auto-dismisses
itself, a backup that silently overwrites yesterday's, a router that
auto-switches billing provider on error — all automatic, all anti-smart.
Three demonstrated flaws:

1. No correctness term: an automatic *wrong* inference scores the same as a
   right one.
2. No cost term: automation that risks something expensive looks free.
3. "Without being asked" is actively wrong as a virtue: asking when
   uncertain is the smart move (a bare 32-hex key must *not* be guessed).

## Round 2 — "smart = reduces user effort by correct inference, risk bounded by reversibility and honesty about uncertainty"

Rubric v2 (0–2 each): **E** effort saved · **C** correctness grounding ·
**R** risk/reversibility · **U** universality · **H** honesty.

**Critique.** Better, and each axis is doing real work — but:

1. **E and U overlap.** "Works on a potato PC" is partly "effort removed".
   Overlapping axes double-count and inflate totals.
2. **No measurability axis.** A benefit nobody can measure before/after is a
   claim, not a feature property (this project's standing rule).
3. **No maintenance axis.** A fragile heuristic nobody maintains is debt
   wearing intelligence's clothes.
4. **No cost-of-smartness term.** A detector needing a 400 MB model download
   to save twenty seconds is anti-smart on the very machine that needs help.
5. **Binary correctness.** Real inference is graded (certain / likely /
   ambiguous); the rubric should reward *proportioning action to
   confidence*, not just being right.

## Round 3 — six axes, graded confidence, net burden

Changes: merge U into E as **net** burden (user effort + hardware/network
cost − cost the feature itself imposes); split C into **V** evidence quality
(deterministic signal > learned > guess); add **M** measurability and **K**
keepability (explainable, testable, bounded state); add **vetoes** — R=0 or
H=0 disqualifies outright, the way the policy gate vetoes an unsafe action
regardless of its other virtues. Fallback-to-manual when evidence is absent
counts inside R.

**Critique.** Two flaws remain:

1. **Assessor capture.** I grade my own ideas; totals drift up. Mitigation:
   calibration anchors — score the known-good reference and a deliberately
   bad control with the same rubric, in public (below). A rubric that passes
   everything measures nothing.
2. **Silent-takeover not yet named.** An inference can be correct, cheap,
   reversible — and still wrong to apply silently when the choice is
   consequential (billing provider, deleting data). This belongs in H/R but
   deserves explicit words: *consequential choices stay the user's*;
   confidence buys convenience, never authority.

## Round 4 — converged definition

> **Smart** (of a software change) = it removes **net burden** — effort,
> knowledge, hardware, money, or time — from the user, through inference
> grounded in **checkable evidence**, with action **proportioned to
> confidence**, errors **cheap, visible, and reversible** (degrading to the
> manual path when evidence is absent), benefit **measurable before/after**,
> behaviour **explainable and testable**, and **consequential choices never
> silently taken over**.

Rubric v4 — six axes, 0/1/2 each, max 12. **R=0 or H=0 vetoes** (not smart at
any total).

| Axis | 2 | 1 | 0 |
|---|---|---|---|
| **E** Net burden removed | removes a prerequisite class (hardware, knowledge, spend) | removes steps in the existing flow | adds burden or cost |
| **V** Evidence | deterministic signal (format, measurement, server's own answer) | strong learned/statistical signal | guess / vibes |
| **R** Reversibility & fallback | wrong guess cosmetic, visible, one-click undo; absent evidence → manual path | undoable with effort | destructive or silent wrong action |
| **H** Honesty & control | uncertainty surfaced with options; user keeps consequential choices | silent only when certain | fake certainty / silent takeover |
| **M** Measurability | before/after number exists (steps, seconds, hit rate) | instrumentable | unmeasurable claim |
| **K** Keepability | pure/isolated, fully testable, no new state | stateful but bounded & owned | mystery heuristic, unowned training loop |

Bands: **10–12 strong**, **7–9 good with named caveats**, **≤6 weak**.
Why this is the converged form: every change from v1→v4 was forced by a
demonstrated flaw (counterexample), not taste; round 4 survived the same
critique that killed its predecessors with only wording tightened. It is
deliberately not acronym-shaped — a mnemonic that distorts the axes would
itself fail axis H.

### Calibration anchors (same rubric, scored honestly)

**Reference — paste-any-key detection** (built, `11bfb0d`): **E2** (removes
platform knowledge, its URL, and the local-hardware prerequisite) · **V2**
(typed prefixes are deterministic; shape-based tiers are labelled likely) ·
**R2** (nothing is written until submit; wrong guess = change the combo) ·
**H2** (ambiguous 32-hex presented as a choice; unsupported platforms named
as such) · **M1** (steps-to-configured is measurable but not yet
instrumented) · **K2** (pure function, 14 tests). **Total 11/12.** Weak axes
named: M, and the residual typed model-name field — which is why idea 3
below exists.

**Control — "LLM-judge router grades every prompt and re-routes it":**
E0 (adds latency + API spend on every message) · V0 (a model's vibe) · R1 ·
H0 (opaque, silently overrides routing) · M0 · K0. **Total 1/12, H-vetoed.**
Not smart. The rubric bites: popularity of the technique is irrelevant.

**Control — "silently fail over to another provider on error":** E1 · V1 ·
**R0** (may spend on a different provider without consent) · H0 · M1 · K1.
**Vetoed despite a mid total.** This is exactly the paste-any-key lesson
inverted: same inference machinery, smartness destroyed by removing the user.

---

## Ideas, scored (all "like paste-any-key": never ask the user for an
## inventory; infer from evidence; degrade to manual)

| # | Idea | E | V | R | H | M | K | Σ | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Paste-any-key detection *(built)* | 2 | 2 | 2 | 2 | 1 | 2 | **11** | reference |
| 2 | **Detect already-running local servers** — probe the five preset ports (Ollama 11434, LM Studio 1234, llama.cpp 8080, vLLM 8000, Jan 1337, `llm_openai.py:52-56`); offer one-click add when `/models` answers | 2 | 2 | 2 | 2 | 2 | 1 | **11** | strong |
| 3 | **Model auto-fill from `/models`** — once address+key set, list models via the existing client (`llm_openai.py:604`) and default the field; closes idea 1's residual typed field | 1 | 2 | 2 | 2 | 2 | 2 | **11** | strong |
| 4 | **Capability profile from measurements, not questions** — health_check already measures disk/RAM/GPU (`health_check.py:780-804`); derive context/tool budgets from the profile instead of asking "what PC do you have?" | 2 | 2 | 1 | 1 | 2 | 1 | **9** | good; budgets must be visible/editable (R1/H1) |
| 5 | **Opt-in key-health probe** — after detection, a user-clicked "test" hits `/models` once: server says yes/no | 1 | 2 | 2 | 2 | 2 | 2 | **11** | strong, small scope |
| 6 | **Adopt config already on the machine** — offer (masked, confirm-first) keys/models found in env-var *names* and sibling-tool configs (Ollama/LM Studio dirs) | 2 | 1 | 2 | 1 | 1 | 1 | **9** | good; stale-key risk is why V/H are 1 — confirm dialog is load-bearing |
| 7 | **One-click "switch platform to match this key"** — extends the built mismatch hint from warning to action, still user-clicked | 1 | 2 | 2 | 2 | 1 | 2 | **10** | strong |
| 8 | **Last-successful config first** — remember the provider/model that last completed a turn; preselect it next launch, labelled "last used" | 1 | 1 | 2 | 1 | 2 | 1 | **8** | good; label prevents silent-default confusion |
| 9 | **Download-size gate** — before suggesting any local model, compare its size to measured free disk; warn/refuse with numbers | 1 | 2 | 2 | 2 | 2 | 2 | **11** | strong; prevents the exact potato-PC trap |
| 10 | **"Run anyway" constrained mode** — with no provider and no local model, start degraded and name the single missing thing, instead of blocking | 1 | 0 | 2 | 2 | 1 | 1 | **7** | good UX, barely "smart" (V0: no inference — rubric correctly separates the two) |

Notes on the non-obvious scores:

- **Idea 2, K=1**: probing needs timeouts/threads discipline (Qt main-thread
  rule applies — results arrive via signal), and a port being open is
  evidence only once `/models` answers, never on connect alone.
- **Idea 4 is the systemic version of the user's own correction**: the
  questionnaire is replaced by health_check's existing measurements. R/H=1
  because an inferred budget that silently throttles a capable machine is a
  silent takeover — the profile must be shown and editable.
- **Idea 10 scoring V=0 is the rubric working as intended**: honesty and
  kindness are virtues, but calling them "smart" would empty the word.

**Recommended build order:** 3 (closes the reference feature's known gap,
reuses `models()`) → 2 → 9 → 5. All four are 10+ with no vetoes and no new
state worth fearing.

---

## The assembly question, judged by the same rubric

*Should some code be replaced with hand-written assembly — only where it
should be written?*

**Where the hot code actually is.** In this ecosystem the expensive loops
are not ours: LLM inference runs inside llama.cpp/Ollama/vLLM vendor kernels
(already C++/SIMD, assembly where it pays). Our owned code — ring IPC
(mmap + memcpy; bounded by memory bandwidth, not instruction choice), the
model scanner, the math hunter, provider glue — is bound by syscall,
allocation, and Python-object overhead. No profile of owned code shows a
kernel where instruction selection is the bottleneck. `native/frame.c`
exists and is dormant (no Python caller, per `docs/OVERLOOKED_PARTS.md`);
as portable C it already compiles to whatever SIMD the target offers —
hand assembly would freeze it to one architecture for ~zero gain.

**When assembly *would* be justified** (all five required):

1. A profile names the kernel (≥ ~10–20% of runtime) — evidence, axis V.
2. The algorithm is frozen (checksums, CRC over IPC frames, a SIMD
   scan/mask loop are the realistic candidates *if* ever profiled hot).
3. A portable fallback ships behind runtime dispatch (asm → C → Python).
4. A measured ≥2× win on that kernel, before/after, on target-class
   hardware — axis M, this project's standing rule.
5. A named owner for the architecture-drift risk — axis K.

**Scored today** ("hand-write assembly for ring/scanner kernels"): E0
(nothing removed from any user) · V0 (no profile exists) · R1 (fallback
complexity) · H1 · **M0** · **K0** → **3/12, not smart**. The honest smart
move is the boring one: keep `frame.c` portable C, profile the scanner and
IPC paths when they next matter, and revisit only if a frozen kernel crosses
the threshold — and even then, intrinsics-bearing C first, assembly last.
Assembly is a tool for proven microkernels, not a general substitute for
C/Rust; in already-native crates (Rust scanner/hunter dispatch) inline asm
would need the same five proofs, and nothing currently meets them.

---

## Convergence note

The loop ran four rounds; rounds 2 and 3 each produced a change forced by a
counterexample (overlapping axes, unmeasurable claims, assessor capture,
silent takeover). Round 4's critique round found no further structural flaw
— only wording. That is the sense in which the definition above is the
objectively best available *to this project*: it is the strongest statement
that survived its own rubric's scrutiny, calibrated against a known-good
feature and two known-bad controls. Future features score against it before
they are built; a feature that cannot state its E/V/R/H/M/K is not ready.


---

## UX expansion — whole-Ultron user experience (2026-12-27)

Scope per owner: **UX of using Ultron only** (~10% of the whole system;
other areas — reliability, performance, security, maintenance — come
later, each with its own ontology). No implementation in this round:
research, ontology, scored list. The full scored list (44 ideas) lives
in Notion page `4427855d-70f1-815a-89cf-f9c32c7aedbf` ("Ultron UX —
smart-ideas ontology & scored list"); this section records the ontology
itself and the build order, scored with the rubric above.

**Upper ontology** — the user's *moments*, not app windows (research
grounding: the real surfaces named in parentheses were inventoried in
the Jarvis tree before classifying):

| # | Area (user moment) | Grounded surfaces |
|---|---|---|
| 1 | Getting started — configure, fit to machine, first success | `SetupOverlay`, `health_center` |
| 2 | Giving intent — wake/PTT/text/drop/camera expression | `core/wake_word.py`, `core/hotkey`, `FileDropZone`, `_CameraPreview` |
| 3 | Watching it work — narration, progress, witness, stop | `_HudOverlay`, `ui_hud.py`, `LogWidget`, evidence |
| 4 | Getting results — answers, artifacts, reformat, undo | chat, `ClipboardPanel`, EvidenceEngine |
| 5 | When things go wrong — mishearing, errors, provider/network, partials | `failure_memory`, `local_fallback`, `health_center` |
| 6 | Orientation — ambient state, health, cost, why-slow | `MetricBar`, `_HudOverlay`, `health_center` |
| 7 | Making it yours — identity, voice, providers, budgets, routines | `CustomizeOverlay`, `ProvidersOverlay`, `PluginSettingsOverlay` |
| 8 | Trust & control — permissions, refusals, privacy, consent, spend | `ConfirmBanner`, policy/Cedar, `MemoryOverlay` |
| 9 | Continuity — resume, memory, learned preferences | `MemoryOverlay`, `knowledge.py`, metacog ledger |
| 10 | Access — every person, every machine (cross-cutting facet) | `AudioDeviceOverlay`, hotkeys, health tiers |

**Lower ontology** (sub-areas; each carries ≥1 scored idea in Notion):
1: key & provider entry · local capability discovery · model selection ·
fit-to-machine · first success · dependency repair.
2: wake/PTT initiation · speech capture & endpointing · expression &
correction · disambiguation · follow-up reference · multi-intent &
non-speech input.
3: live narration · progress & ETA · stop & partial results ·
computer-use witnessing · queue transparency.
4: answers with receipts · reformatting · undo · artifacts & clipboard.
5: failure explanation · step-level retry · provider/network trouble ·
offline capability · misunderstanding recovery.
6: one-line status · cost awareness · slow diagnosis · state honesty.
7: identity & voice · defaults learned · routines · budget ownership.
8: permission receipts · refusals with alternatives · privacy
dashboard · consent ledger · spend circuit-breaker.
9: welcome-back brief · learned-things editor · entity memory · session
replay · failure memory applied.
10: modality parity · adaptive chrome · screen-reader labels ·
slow-machine tier · pace personalisation.

**Headline scores** (Σ/12, pre-implementation): eleven ideas at 11 —
paste-any-key (built), local-server detection, model auto-fill,
download-size gate, 60-second proof loop, key-health probe,
disambiguation chips, always-present stop, reformat-without-recompute,
plain-language failure + one next step, didn't-understand chips, cost
meter, slow-machine tier. One deliberate veto in-batch: silently
auto-sending predicted follow-ups on the user's behalf (R0/H0).

**Recommended build order** (shared machinery first):
1. Chips machinery — disambiguation + didn't-understand (one mechanism,
   two moments).
2. Plain-language failure + one next step (classifier also serves
   dependency fixes).
3. Model auto-fill — completes the shipped paste-any-key feature.
4. 60-second proof loop — first-success measurability.
5. Reformat without recompute — zero-spend answer transforms.
6. Slow-machine tier test matrix — potato-PC promise as tested contract.


---

## Beyond UX — the other ~90% of Ultron (2026-12-27)

Owner's question: after user experience, what other basis can smartness
use? Answer adopted: the SMART **core is domain-invariant** — V
evidence, R reversibility/fallback, H no silent consequential takeover,
M measurable before/after, K keepable. Only axis **E is re-based per
area**: burden removed from that area's stakeholder. Separate per-area
rubrics were considered and rejected — scores would stop being
comparable across Ultron. Full scored list (~46 ideas + 3 vetoes) in
Notion `4427855d-70f1-815a-89cf-f9c32c7aedbf`, section "Beyond UX".

| Area | E-basis (burden removed from…) | Evidence exemplar | Silent-takeover exemplar (H0) |
|---|---|---|---|
| Performance | machine (cycles/memory/energy) | profiled hot paths | silently degrading quality |
| Reliability | operator (outages, lost work) | measured recovery rates | silent retry storms |
| Security | risk (exposure + review effort) | Cedar verdicts, baselines | blanket auto-approval creep |
| Correctness | doubt (untested claims, drift) | parity vectors, mutant kills | green-by-vacuity theatre |
| Cognition | decisions (misroutes, overflow) | metacog outcome history | silent model/provider swaps |
| Memory systems | forgetting (re-learning, staleness) | verified timestamps | silent belief overwrite |
| Integration | coupling (glue code, wiring) | capability probes | unscoped plugin authority |
| Observability | blindness (time-to-diagnose) | check trends, evidence chains | default surveillance capture |
| Cost stewardship | spend (money/quota) | measured spend vs cap | silent budget cuts |
| Evolution & maintenance | change (review risk, CI minutes) | ceilings, apply-checks | unverified self-update |
| Data & protocol integrity | corruption/drift repair | parity + rehearsal probes | unrehearsed in-place migration |

**Upper ontology** = those 11 areas; **lower ontology** = 3–5
sub-areas each grounded in inventoried modules (`failure_memory`,
`preflight`, `autonomy_governor`, `goal_verifier`, `plan_state`,
`context_manager`, `local_fallback`, `emergencies`, `telemetry`,
`knowledge`, `mcp_client`, `addon_runtime`, `hot_repair`, `selfupdate`,
`model_discovery`, `ring`, `health_check`, `math_bug_hunter`,
`check_secrets`, policy/Cedar, proto + migrations).

**Headline scores** (Σ/12, E re-based; pre-implementation): 11s —
announced local-fallback ladder, plan checkpoint + crash resume,
zero-spend paths first, capability-negotiated provider onboarding.
10s include hot-path ledger, incremental discovery, failure-memory
retry shapes, preflight gating, verified-done gate, policy-drift
alarm, surviving-mutant→test, parity fuzzing, canonical-vector gate,
health-trend deltas, delta-patch freshness CI, ceiling-debt trend,
blast-radius CI selection, schema-drift detector, migration rehearsal.
**Vetoes in-batch:** learn-to-auto-approve tools after N approvals
(R0/H0); default-on full screen/audio diagnostic capture (R0/H0);
unrehearsed in-place auto-migration (R0).

**Recommended build order:** 1) schema-drift detector (closes the
recorded migration↔proto residual) · 2) delta-patch freshness gate ·
3) plan checkpoint + crash resume · 4) zero-spend paths first ·
5) capability-negotiated provider onboarding · 6) announced local
fallback ladder.


---

## Fractal deepening — level-3 micro-ideas (2026-12-27)

Method: the same five SMART questions repeat at every scale (whose
burden · what evidence exists here · what is reversible · what must
never be silent · how measured). Decomposition **stops** when a node is
one testable behaviour — below that is implementation, not design — or
when children's mechanisms merely repeat the parent's. Depth legend:
L1 upper area → L2 lower → L3 micro → L4 sub-micro (flagship branches
only, earned at build time). Full list (~190 L3 ideas + 3 L4) in
Notion `4427855d-70f1-815a-89cf-f9c32c7aedbf`, section "Fractal
deepening", nested under all 21 areas (10 UX + 11 system).

**Flagship L4 branch** (Data integrity → Proto parity → Taxonomy diff
renderer — the schema-drift detector's core):
- rename-vs-delete disambiguation by field-number continuity — 9/12
- severity grading (breaking blocks, additive warns) — 10/12
- owner routing per taxonomy module — 9/12

**L3 11/12s:** single-model preselect · stage-failure localization ·
fix-verification loop · open-loop detection · first-launch tier
self-test · vacuity alarms · protected-set invariant test (protected
instructions provably never trimmed).

**Pattern the fractal exposes:** at every depth the winners are the
same shape — infer from a measured signal, act in proportion to
confidence, receipt the action, degrade to manual without evidence.
Depth adds *where* that shape applies (a truncated key, a flaky check,
a stale belief), never a new shape. Future rounds therefore generate
L4 only for branches being built; the map is complete enough to build
from at L2/L3.


### Fractal batch implemented (2026-12-27)

The ~190 fractal micro-ideas were then implemented under an explicit
perfect-implementation definition (`docs/PERFECT_IMPLEMENTATION.md`:
10 criteria, R/H vetoes inherited, batch perfect = ≥90% of deliverables
at ≥18/20 with no zero). 12 deliverables shipped — taxonomy drift
detector (SYS11 flagship incl. its L4s), vacuity scanner + invariant
map (SYS4), flake scoring (SYS8), scan diff/fingerprint (SYS1), retry
shapes (SYS2), protected-set invariant (SYS5), partial verdicts (SYS2),
secret-shape corpus (SYS3), ledger self-check (SYS6), truncated-key
warning (UX1) — scored **12/12 perfect, mean 19.8/20**, after eight
critique-fix rounds driven by the tools scanning this repo itself.
Remaining fractal items are deferred with named blockers (Qt-unavailable
sandbox, network-dependent, Lean toolchain absent, §2.8 unspecified) —
accounted in the scorecard doc, never counted as done. No veto lifted.
