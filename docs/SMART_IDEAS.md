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
