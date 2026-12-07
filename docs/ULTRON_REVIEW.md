# Ultron: state review, and what Roamies means for it

**Date:** 2026-12-05
**Subject:** `tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS`
**Question from the owner:** is it finished, can it run on a laptop without bugs,
can harder tests make it complete — and should it take features from
`KenKaiii/Roamies`?

Everything below was measured on a checkout of `main` (commit at 2026-12-04),
not inferred from the README.

---

## 1. Is Ultron "fully made"?

**No, and "fully made" is the wrong target.** It is a large working application
with an unusual amount of self-checking, and it is not something a laptop user
can install and forget. Measured facts:

| Measurement | Result |
| --- | --- |
| Python files | ~251–383 depending on how you count (docs/generated included) |
| Line count (its own tool) | 94,825 |
| Declared tests | ~1,737 across 139 test files |
| CI on `main` | green: `fast-checks` and `verify` both passed at the last pushed commit |
| Test run reported in `verification-results.txt` | `OK (skipped=8)` for the suite, plus separate gate, migration and mutation runs |
| Lint | its own ratchet gate is strict on *changed lines only*; the codebase carries ~2,200 findings of its broader rule set (~550 under the rules CI enforces) |
| Undefined names (`F821`) anywhere | **zero** — no dead references |

The important limitation is written by the project itself, and it is honest:

> This suite exercises the app in-process on this machine… It does **NOT** prove
> native Windows behaviour, a real microphone or speaker, screen capture, or a
> real browser."

So: the logic is tested, the *hardware and desktop integration* is not. That is
precisely where "it works on my laptop" bugs live — audio devices, WASAPI,
screen capture permissions, UI automation against real apps, GPU/driver issues,
and Windows-specific window handling.

**Can it run on a laptop without bugs?** No honest answer is "yes". A realistic
answer: it can *start* and most features can work, and the failure surface is
the parts that need real devices and real apps. It is an ambitious
platform-integration project; those do not reach "zero bugs", they reach "known
failure modes with clear messages". Some of that message quality already exists
in this codebase — for example the pinned note that Qt 6.12 segfaults when
constructing an audio output with no audio backend, so the requirement ceiling
sits below it. That is exactly the right kind of bug handling.

## 2. Would "very hard tests" make it complete?

Partly — and the direction matters more than the difficulty.

**What harder tests would genuinely add:**

- A **real-hardware smoke test on the target machine**, which the project already
  has in `scripts/verify_all.py` and reports `SKIP` for. Running it on the actual
  laptop and recording the result is worth more than a thousand unit tests.
- **Failure-mode tests**: no microphone, no speaker, no GPU, no network, browser
  engine missing, permissions denied. These are the laptop reality, and each one
  should end in a clear message rather than a crash. Hard to write well, cheap to
  run.
- **Long-run tests**: memory and thread growth over hours, reconnects, wake from
  sleep, audio device change mid-session.

**What harder tests would not add:** coverage percentages, or tests for tests'
sake. A suite of 1,737 tests that already runs green does not need more of the
same; it needs tests aimed at the untested boundary (hardware, desktop, time).

**The uncomfortable point:** "make it pass these hard tests" can be satisfied by
weakening the tests. The project already guards against that with a mutation
gate and a proof gate. Any new hard test should follow the same rule: it must be
able to fail for a real reason, and something must prove it still can.

## 3. Roamies: what can actually be taken

**Licence first, because it decides everything else.**

Roamies is **AGPL-3.0**. Ultron is **CC BY-NC 4.0**. AGPL is a strong copyleft:
if AGPL code becomes part of Ultron, Ultron has to be distributed under AGPL
terms — and AGPL §13 extends that to users interacting with it over a network.
That is a licensing decision for the owner, not a technical one, and it cannot
be undone by a comment in a file.

**Architecture second.** Roamies is a Tauri 2 app: a Rust shell, a Node sidecar
running the agent, and shared browser JavaScript. Ultron is Python + PyQt6 with
a Rust sidecar. Copying JavaScript into a Python app is not a port; it is a
rewrite of the feature in another language.

**What that leaves, in order of value:**

1. **Behaviour to reimplement from observation — no licence issue.** The
   features are ideas, and ideas are not copyrightable. Ultron can gain:
   *cursor-riding companion*, *talk-and-circle-this*, *reminders down to the
   second with repeats*, *drawing on screen to point at the exact control*,
   *a discrete text-entry mode beside the cursor*, *multiple client backends
   (sign in with Claude/ChatGPT, or an API key)*. Several of these Ultron
   already has in some form (`actions/reminder.py`, `core/avatar_mesh.py`,
   pen/ink drawing in the sidecar) — the gap is worth measuring per feature
   before writing anything.
2. **Reading its source for the design, then writing Ultron's own version.**
   Legitimate and normal. Must be recorded as "derived from studying Roamies"
   in the commit, with the date and the file read, so the provenance is honest.
3. **Copying its code.** Only with an AGPL decision from the owner, applied to
   the whole of Ultron. Not recommended for a personal project that mixes
   CC BY-NC source.

## 4. "Whenever Roamies updates, update Ultron automatically"

**Not safely, and the reason is structural.** Tracking an AGPL repository and
automatically importing its changes into a differently-licensed, differently-
architected application is (a) a licence violation waiting to happen and (b) a
pipeline that installs unreviewed third-party code into an assistant that has
control of the desktop. Both are unacceptable.

**What is safe and useful**, and Ultron already has the pattern for it: its own
`upstream-watch.yml` reads a pinned upstream, compares, and opens **one issue**
describing what moved. It cannot change the repository, by design.

That pattern should be reused for Roamies:

- a scheduled workflow reads the Roamies repository at its latest release,
- it diffs against a stored pin (`docs/upstream/roamies-pin.json`),
- it opens one issue titled "Roamies moved: <version>", listing the changed
  areas and which of Ultron's tracked features they touch,
- **a human decides** what to re-implement, and the implementation is a normal
  reviewed change.

Automation writes the *notice*; it must never write the *code*.

## 5. "Can Ultron update without restarting?"

**Partly yes, already.** Ultron's `custom_jarvis/selfupdate.py` already does the
right thing: after `git pull --ff-only`, it reloads only *leaf* modules
(`actions/*`, `plugins/*`) at a safe boundary, and sets `restart_required` when
core files changed. That is the correct design; hot-reloading the process that
owns the audio loop and the UI thread is how you get a half-updated application
that crashes later.

The honest framing: **leaf changes hot-reload, core changes need a restart.** A
restart-required flag the app shows and acts on is better than a seamless reload
that corrupts live state. Ultron should keep that boundary and improve the
message, not remove the boundary.

## 6. "Would Ultron be able to self-evolve?"

It already has the machinery, and it is deliberately constrained:

- `core/self_change.py`: propose → rehearse in a copy → **two confirmations on
  two different channels** → apply with hash check and backup → revert.
- Referee files (`core/policy.py`, `core/confirm.py`, `core/self_change.py`,
  `scripts/proof_gate.py`, keys, `.github/`) are off-limits to it.
- `custom_jarvis/self_healing.py` synthesises parameter adapters when tools fail.

That is a sensible, honest design — and it is *not* "self-evolution" in the
sense of an AI rewriting itself freely. Two reasons it should stay that way:

1. **The referee files are the safety property.** Software that can edit its own
   policy can authorise anything, and then no constraint is real.
2. **Verification is the bottleneck, not proposal.** An agent can generate
   changes far faster than they can be evaluated. The rehearsal step and the
   proof gate are what make the difference; removing them turns self-modification
   into a random walk with a desktop's permissions.

So: it can evolve **within a boundary it cannot move**, with human confirmation
at the gate. That is the most that can honestly be built, and it is already
built.

---

## 7. What I recommend, in order

1. **Run `scripts/verify_all.py` on the actual laptop** and read the SKIP list.
   That list is the real bug backlog, and it is more valuable than any test I
   could add from a Linux sandbox.
2. **Write the failure-mode tests** (no microphone, no network, no GPU, no
   browser engine). Those are the laptop bugs.
3. **Take Roamies features as behaviour, not code.** Measure which ones Ultron
   genuinely lacks; several may already exist.
4. **Reuse the upstream-watch pattern for Roamies**: an issue, not a merge.
5. **Leave self-evolution's boundaries alone.** They are the reason it is safe.

## 8. What I did not do, and will not do without you

- I did not modify Ultron. It is a different repository, and the work above is
  a plan, not an implemented change.
- I did not copy anything from Roamies: it is AGPL and that decision is yours.
- I did not add automation that writes code from another repository.


---

## 9. AGPL, in plain terms

You asked what AGPL means. Short version:

- **MIT** (what most small tools use): take it, change it, ship it, keep your own
  code private. Just keep the copyright notice. This is the licence on
  `theory-of-everything`'s README (though the file itself is missing).
- **GPL**: if you build on it and give the program to someone, you must also give
  them your source. Your program becomes GPL.
- **AGPL** is GPL with one extra rule, §13: **if people use your program over a
  network, they are entitled to the source too.** It exists to stop a company
  taking free software, improving it, and running it as a paid web service
  without giving anything back. Roamies is AGPL.

For Ultron, the practical consequences:

1. **Copying Roamies code into Ultron would put all of Ultron under AGPL.** Not
   just the copied part. That is what "viral" means, and it cannot be undone by
   a comment.
2. **Ultron is CC BY-NC 4.0**, which is not even a software licence and forbids
   commercial use. Mixing the two creates a licensing mess with no upside for a
   personal project.
3. **AGPL only reaches expression, not ideas.** The *behaviour* — a companion
   that rides the cursor, drawing on screen, reminders to the second — can be
   reimplemented freely. Nobody owns "show a circle around the button".

So: read Roamies, learn from it, write Ultron's own implementation. That is both
legal and, because the stacks differ, the only practical route anyway.

## 10. The drawing feature — what "studying" needs

This is the Roamies behaviour worth taking, and it is worth specifying precisely
because "drawing" is three different capabilities that get confused:

| Capability | What it does | Difficulty in Ultron |
| --- | --- | --- |
| **Annotate** | draw a circle/arrow/label on the screen, anchored to a place | moderate: a transparent click-through overlay window |
| **Annotate and stay** | the drawing survives until dismissed, follows the window it is anchored to | harder: needs window tracking |
| **Ink while thinking** | freehand writing while narrating, then have it read back | hard: needs stroke capture plus handwriting recognition |

For studying specifically, the useful sequence is:

1. You photograph or screenshot a page, diagram, or problem.
2. Ultron reads it (it already has screen capture and vision).
3. It **points**: circles the relevant part, numbers the steps, draws an arrow to
   the next line. This is *annotate*, and it is the valuable one.
4. Optionally it keeps the marks while you scroll, then clears them on command.

Recommendation: build **annotate** only, as a separate overlay window that never
takes focus and never intercepts clicks (except on its own controls). Resist
scope creep into "the assistant draws a full diagram on a whiteboard": that is a
different product and a much larger job.

The honest bound: an overlay that draws over other apps cannot work everywhere.
Full-screen exclusive games and some DRM-protected windows will not show it. It
should say so instead of drawing nothing.

### Where this goes

Ultron is a different repository, and this is a plan, not an implementation.
The next step is a feature brief in Ultron, measured against what it already has
(`custom_jarvis/` already contains ink/pen drawing code, and `core/avatar_mesh.py`
handles the avatar, so some of this may exist in a different form).


---

## 11. The "rewrite it in Rust" question

See `docs/RUST_PORT_PLAN.md` for the full procedure and a measured example.
Short version:

- A general Python → Rust translator does not work and cannot be made to work
  cheaply: Rust needs ownership and types that Python never records.
- What works is moving **one measured hot spot** to a small Rust library called
  from Python, keeping the Python version as the reference and fallback.
- Run over Ultron's `core/`: 885 functions, 68 triage as portable, and the best
  pure candidate turned out to be **0.57 ms per call** — not a bottleneck.
  The correct outcome of that measurement is "do not port it".
- No Rust was compiled for this repository: the sandbox has no toolchain and
  cannot download one. The Rust in `RUST_PORT_PLAN.md` is marked as untested.
