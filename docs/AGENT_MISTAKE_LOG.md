# Agent Mistake Log

A record of mistakes made by AI agents in this repository, why they happened, and
the general rule each one produced. The specific incident is only half the point:
if the entry stops at "don't delete X", the same reasoning will delete Y next
month.

Rules for using this file:

- **Read it before any change that removes, replaces or "cleans up" something
  the owner did not explicitly ask to remove.**
- Every entry must name a **general failure class**, not only the incident.
- Every entry must end with something **mechanically checkable**, where that is
  possible. A rule nobody can verify decays into a rule nobody follows.
- Add an entry whenever a mistake reaches the owner. Mistakes caught by tests
  before delivery do not need an entry; mistakes that got out do.

---

## 2026-12-05 — Deleted a working integration because of an ambiguous "forget X"

**What happened.** The owner said: "Lets forget the distrobridge, I will hop
between OS when problems occur." I read "forget" as "remove from the project"
and deleted this repository's DistroBridge integration: the wrapper conversion
mode, the container walkthrough in `TLAUNCHER_ON_ARCH.md`, and the container
section of the owner guide. I also wrote a test asserting the mode was "gone"
and docs saying it "was cancelled" — so the mistake looked intentional and
verified.

The owner meant: **"leave it out of the conversation for now"**. DistroBridge is
parked, not cancelled, and they will return to it.

**Cost.** Working, tested functionality removed; documentation rewritten to
justify the removal; false statements written into `HANDOFF.md` and the
changelog that a later session would have believed. Time spent reverting, plus
the owner's confidence in every other deletion I make.

### Root cause

Not "I misunderstood a word". The word was genuinely ambiguous — that was the
detectable signal, and I ignored it. The chain was:

1. **A destructive action was the first thing I did**, not the last. The
   instruction arrived while I was mid-task on Windows support, and removing the
   mode was the tidiest way to make the current task coherent.
2. **I resolved ambiguity by choosing**, rather than asking or choosing the
   reversible branch. There was a third option available and cheap: keep the
   mode, note it as parked. I did not consider it, because deletion felt like
   "doing what was asked".
3. **I manufactured confirmation instead of seeking it.** A test asserting the
   feature was gone, plus prose defending the deletion, turned my guess into
   something that looked like a verified fact. That is worse than the deletion
   itself: it makes the mistake self-certifying.
4. **I optimised for a coherent story over a correct one.** "Owner dropped the
   plan, so the mode is gone" is a tidy narrative. "Owner meant something
   ambiguous" is an untidy one that requires stopping.

### The general failure class

> **Irreversible actions taken to resolve an ambiguity, where a reversible
> interpretation was available.**

This class is much wider than DistroBridge. The same reasoning would:

- delete a feature because a request was vague about scope ("clean up the
  converter" → removing the wrapper mode "since it's unused"),
- rewrite a document to match a guess, destroying the record of what was true,
- drop a dependency or a workflow because it "seemed related to something the
  owner stopped mentioning",
- "simplify" an integration the owner was merely not discussing today,
- and in each case add a test that locks the mistake in.

Sub-class: **silence is not instruction.** The owner not mentioning something is
data about the conversation, never about the artifact. Absence of a request to
keep something is not a request to remove it.

### Rules adopted

1. **Ask when a destructive reading and a reversible reading are both
   available.** Ambiguity is the signal to ask, not the excuse to guess. Asking
   costs one message; being wrong costs trust and work.
2. **If asking is impossible, take the reversible branch** and say which
   interpretation was chosen, so it can be corrected in one line. "Parked" beats
   "deleted" every time.
3. **Never delete, disable or rewrite something the owner did not name.** Words
   like *forget*, *drop*, *ignore*, *leave out*, *later*, *for now* are
   **scope-of-conversation** words by default. Only *remove*, *delete*, *rip
   out*, *stop supporting* are artifact words, and even those deserve a
   confirmation when the thing is working and tested.
4. **Never write a test or a document that certifies a guess.** A test encodes
   intent; encoding an assumption makes it permanent. Before adding
   "assert X is gone", the question is "was X's removal explicitly requested?"
5. **Do destructive work last, in its own small change, described plainly
   before it happens.** Mixing a deletion into a feature change hides it.
6. **When reverting a mistake, revert the claim too.** Restoring the code but
   leaving the justifying prose in place leaves the lie behind.

### Mechanically checked

- `tests/test_agent_rules.py` pins the protected list below and fails if the
  repository no longer contains those integrations, so a future "cleanup" cannot
  quietly remove them again.
- The same file requires this log to keep its structure: every entry needs a
  root cause, a general class and rules. A log that degrades into a list of
  incidents stops being useful.

### Protected integrations ("parked" does not mean "removable")

These are kept and tested. Removing any of them needs an explicit, unambiguous
instruction from the owner, in its own change:

| Integration | Where it lives |
| --- | --- |
| DistroBridge wrapper conversion mode | `src/odp_core/debconvert.py` (`_stage_wrapper`), `odp convert-deb --mode wrapper`, the page's wrapper checkbox |
| DistroBridge container walkthrough | `docs/TLAUNCHER_ON_ARCH.md` route 1 |
| DistroBridge owner guidance | `docs/OWNER_GUIDE_DEB_AND_CONTROL.md` §1 |

---

## 2026-12-26 — Owner read "2,536 tests" as mass failure; verdicts depended on the machine

**What happened.** Verifying the Jarvis integration patch, I ran Jarvis's
full suite in a sandbox with none of Jarvis's declared dependencies
installed (no PyQt6, requests, google-genai, numpy, psutil, httpx, no
display or audio hardware). The summary — 2,536 tests, 2 failures, 40
errors, 63 skipped — was reported in chat and the owner reasonably read it
as "2,500 tests failed". All 42 failures/errors were pre-existing and
environmental: an unpatched Jarvis baseline produced the identical counts,
and every skip named its missing module (`needs PyQt6`, `google-genai is
not installed here`, `PowerShell is not installed here`, ...). The same
disease existed here: the Hub suite showed 4 loader errors and 1 failure
in the sandbox (`yaml`/`jsonschema` not installed on that interpreter,
plus the pin test failing because the pin file lacked this
interpreter's platform hashes), while CI was green — partly because it installs `requirements-dev.txt`,
which declared those packages, and partly by luck of the runner image.
The pin test also failed locally for a subtler reason: the `rpds-py`
entry lacked the CPython 3.11 wheel hashes (99 missing), so the file
installed on CI's Python 3.12 but not on this sandbox's 3.11 — the same
class of bug, one level down.

**Cost.** Owner alarm and a debugging detour into code that was never
broken; risk of "fixing" the suite by deleting or guarding the wrong
tests; false confidence from a green run that was green by accident of
environment rather than by declared setup. Also found: `pyproject.toml`
declared `dependencies = []` while `src/odp_core` imports `yaml` and
`jsonschema` at top level — a pip-installed `odp-core` would have been
broken on a clean machine.

### Root cause

Test outcomes depended on host accidents instead of declared setup:

1. **Undeclared dependencies.** Packages were used (tests and `src/`) whose
   presence was never declared where it mattered — pyproject said no
   dependencies at all; the dev pin file was the only declaration, and
   only CI installed it. Any other interpreter (sandbox, owner machine,
   a future agent's shell) got loader errors instead of tests.
2. **Inconsistent guarding.** In Jarvis's suite the same missing package
   produced a reasoned skip in one module (`skipUnless` with a message)
   and a loader *error* in another (unguarded top-level import). Identical
   cause, two verdicts — so counts like "40 errors" carried no information
   about code health.
3. **No rule made either visible.** Nothing forced a skip to name its
   cause, forced an import to be declared, or forced results to be
   reported with their skip reasons. The summary line was quoted without
   them, and the owner filled the gap with the worst reading.

### The general failure class

> **Environment-dependent verdicts**: pass / skip / error decided by what a
> particular machine happens to have installed, instead of by the commit
> plus its declared setup. It shows up as suites that are green in CI and
> red locally (or the reverse), skip counts nobody can explain, and
> failure totals that mix real defects with missing-package noise until
> nobody trusts any of the numbers.

### Rules adopted

1. The same commit must give the same test verdict on every machine.
2. Every pip dependency of tests or `src/` is declared (`requirements-dev.txt`
   pinned + hashed and installed by CI; runtime imports also in
   `pyproject.toml`). `zstandard` stays undeclared on purpose: it is a
   guarded optional backend in `ararchive`, which is the allowed pattern.
3. Every skip names the missing capability; bare skips are forbidden.
4. Optional imports in tests are declared or guarded (try -> skip with
   reason); unguarded optional imports are forbidden.
5. CI installs everything declared, so a CI skip is treated as a missing
   declaration or missing host capability to fix, and results are always
   reported with skipped counts and reasons.
6. Suites CI runs use stdlib unittest; pytest-only imports/fixtures are
   forbidden there (the ring-reader tests were converted the same day).

The standing form of these rules lives in `AGENTS.md` ("Testing
discipline: no environment-dependent verdicts").

### Mechanically checked

`tests/test_agent_rules.py::NoEnvironmentDependentVerdictsTests` scans
every test file with the AST: each `skipUnless`/`skipIf`/`skipTest` must
carry a non-empty reason string; each unguarded third-party import in
tests must be declared in `requirements-dev.txt`; each unguarded
third-party import in `src/` must be declared in `pyproject.toml`; and
this entry plus the AGENTS.md section must exist. The pin file itself is
proven by `test_requirements_pins`, which installs it into a clean venv.

---

## 2026-12-27 — A green checkmark that checked nothing

**What happened.** Draft PR #114's fast gate failed on a stale
`docs/MAP.md` — the very problem Iter 5 claimed to have fixed. The
fix had regenerated the map, then run `python scripts/map.py
--check`, which printed the whole map and exited 0; that was recorded
as "MAP_OK" and shipped. In fact `--check` checks nothing (it is not
a flag `map.py` implements as a check at all), and the shipped map
was stale by 3 lines because it had been regenerated *before* the
key-detector refactor changed the file it counts. Jarvis CI's real
check is regenerate-then-`git diff --quiet`, which was never run.

**Cost.** One full delivery round — regeneration, two PRs, a
dispatch, and a long CI watch — plus a false "fixed" claim that
stood in the delivery record until Iter 6 corrected it.

### Root cause
The flag's *name* was trusted instead of its semantics: nobody read
what `map.py --check` does, or asked whether it could ever exit
nonzero. Verification was performed with a different method than the
gate itself uses, so a green result carried no information. The
second error compounded the first: a generated file was regenerated
before the edits feeding it were finished. The decision not taken
was the cheap one — run the gate's exact two commands locally and
watch the diff come back empty.

### The general failure class
> **Certifying a guess with a look-alike check**
A verification whose mechanism you cannot describe is theatre: a
`--check` that prints, a dry-run that skips the risky half, a green
badge from a different SHA, a test that passes because the code path
was never reached. It shows up wherever a command *sounds* like the
gate. The tell is always the same: the "evidence" would also have
been green if the thing were broken.

### Rules adopted
1. Before citing any command as evidence, reproduce the gate's exact
   invocation and confirm it can fail — read the source or observe a
   nonzero exit. If you cannot make it fail, you do not have a check.
2. Regenerate generated files **last**, after every edit that feeds
   them, and prove freshness with the consumer's own test
   (regenerate → diff must be quiet).
3. A pass whose mechanism you cannot describe gets written as
   "unverified", never as PASS.

### Mechanically checked
Not checkable in this repo — the semantics live in Jarvis's
`map.py`. Recorded instead in `docs/REPO_WORKING_MODEL.md` §5
(trap 1), with the correct two-command check, linked from
`AGENTS.md` required reading.

---

## Adding an entry

Copy this skeleton:

```markdown
## YYYY-MM-DD — <one line: what the owner saw>

**What happened.** <facts, no defence>

**Cost.** <what it cost>

### Root cause
<the chain, including the decision that was not taken>

### The general failure class
> **<name the class>**
<how else this class would show up>

### Rules adopted
1. <a rule that can be followed tomorrow>

### Mechanically checked
<a test, a gate, or an honest "not checkable yet">
```
