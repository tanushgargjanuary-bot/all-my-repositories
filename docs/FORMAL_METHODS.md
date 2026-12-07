# Lean, and what formal methods are actually worth here

You asked whether Lean — the proof assistant used for mathematical theorems — helps
this project. Direct answer: **not today, and not for the reason people usually
give.** But the *idea* behind it earned its keep immediately, and it found a real
ordering bug in the merge gate. This document is the honest accounting.

## 1. What Lean is

Lean is a programming language and proof assistant: you state a theorem, and a small
trusted kernel checks every step of the proof. Used for real mathematics
(Fermat's Last Theorem, sphere evolutions) and for real software (a verified C
compiler, parts of AWS's cryptography). Its strength is **unbounded** statements:
"for every possible execution", "for every natural number", "for every input of any
size". A test can only sample; a Lean proof covers all of it.

Its cost is the toolchain: a package manager, a build system, a math library that is
gigabytes, and a skill that takes months. None of that is available in this sandbox,
and none of it is free to maintain on a laptop.

## 2. Does this project need that?

No, and the reason is measurable. The rules that must not be wrong here are **finite
tables**:

| Rule | Inputs | Cases |
| --- | --- | --- |
| May automation merge this PR? (`promotion.py`) | checks (4) × mergeable (3) × draft (2) × open (2) × allowlist (2) × lease (3) × base drift (2) | **576** |
| Which task transitions are legal? (`state_machine.py`) | 5 states, 12 declared edges | trivially small |

576 cases is not a sample. Checking all of them **is** the proof — the same proof a
Lean theorem would give, mechanised by Python's interpreter instead of by Lean's
kernel. There is no "for all" left over after the loop finishes.

So `tools/rule_prover.py` does exactly that, with no new dependency, no network and
no toolchain:

```bash
python tools/rule_prover.py all      # 11 properties over 576 exhaustive cases
python tools/rule_prover.py list     # what each property means
```

## 3. It found a real bug in five minutes

The property **"a known failure is never answered with WAIT"** failed on the existing
code:

```
counterexample: checks=failure mergeable=None draft=False open=True
                policy=allow holder=agent lease=True
```

`decide_promotion` checked `mergeable is None` **before** `checks is FAILURE`. So
when GitHub was still computing mergeability and a test had already failed, the
answer was `WAIT — retry later`, for something that can never succeed. An automated
caller would have retried forever, and a human reading the log would have seen "still
working" instead of "this failed".

No hand-written test caught it, because nobody wrote the case `checks=failed AND
mergeable=unknown`. That is precisely the class of bug that exhaustive checking
exists for: the combination nobody thought of.

**Fix:** a known failure is now checked before anything that can only produce WAIT.
**Regression test:** `tests/test_promotion.py::test_a_known_failure_is_not_hidden_behind_unknown_mergeability`,
which names the counterexample so it cannot come back.

## 4. What the properties say, in plain words

| Property | Meaning |
| --- | --- |
| promote implies all preconditions | automation never merges a draft, a failing PR, an unallowlisted repo, or without the lease |
| nothing unknown promotes | "unknown" is never permission |
| failure is never a wait | a failed check rejects; it does not say "try again" |
| empty allowlist permits nothing | the safe default is still safe |
| every decision has a named reason | every decision can be audited |
| promote is deterministic | no hidden state in the decision layer |
| base drift blocks a protected branch | a stale review is not a review |
| the transition graph is closed | no edge names a state the program does not know |
| terminal states absorb | "finished" means finished |
| every state can finish | no livelock and no dead end |

And the checker is itself tested by planting broken rules — a checker that cannot
fail proves nothing (a mistake already recorded in `MISTAKE_CATALOGUE.md`).

## 5. Where Lean would genuinely pay

Name the line, so this is not a taste argument:

- **Unbounded state.** Retries with time, a scheduler, concurrency, a protocol with
  reconnection. "For all interleavings" is a claim a loop cannot check.
- **A cryptographic or arithmetic construction.** "This cannot leak the key" is a
  theorem about all inputs, not about the inputs you tried.
- **A compiler or interpreter.** Correctness is a relation between two languages.
- **Money or safety.** If being wrong is unrecoverable, the toolchain cost is cheap.

This project has none of those today. Its risk is *governance*: does the right rule
run in the right order. That risk is finite-state, and finite-state risk is cheaper
to eliminate exhaustively than to prove in Lean.

## 6. The cheap middle ground, and where it stops

What is done here — exhaustive enumeration of a finite table plus a property named in
English — is often called *model checking without a model checker*. It is not the
same as Lean, and the differences matter:

- It checks **the rule table**, not the whole program. It says nothing about the code
  that gathers `PullRequestState` from GitHub.
- It assumes the enumerations above are complete. A new check state added later and
  not added to the list would be missed — so the space size is asserted in a test
  (`> 400 cases`), which fails loudly if the space silently shrinks.
- It cannot prove anything about time, memory or concurrency.

Saying that plainly is the point. A tool that overstates its guarantee is worse than
no tool, because people stop reading the rule.

## 7. Recommendation

- **Do not adopt Lean.** Cost with no matching risk, on a laptop, for a zero-cost
  personal project.
- **Do keep the exhaustive checker**, and add a property whenever a new "may we
  proceed?" rule appears in `promotion.py` or `state_machine.py`.
- **Revisit** if this project ever grows a scheduler, a retry protocol with timing,
  or a security proof. That is the trigger, and it is written down here so the
  decision does not depend on anyone's memory.
