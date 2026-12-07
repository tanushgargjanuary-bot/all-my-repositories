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
