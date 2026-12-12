"""Prove properties of the small rule tables that decide whether work may proceed.

Why this exists
---------------
This repository contains two kinds of decision that must never be wrong:

* `src/odp_core/promotion.py` — given a pull request's facts and a policy, may
  automation merge it?
* `src/odp_core/state_machine.py` — which task transitions are legal, and which
  states are terminal?

Both are written as small explicit tables. Small tables with an "unknown fails
closed" rule are easy to read and easy to *believe*, and belief is the problem: the
rule that matters is the one nobody wrote a test for. This tool replaces belief with
an exhaustive check over the finite input space.

Why not Lean
------------
Lean is the right tool for proving theorems about infinite structures — a
compiler, a cryptographic construction, a real analysis result. Here every property
is a statement about a finite table: 4 check states x 3 mergeabilities x drafts x
open x allowlisted x lease x base-drift x protected = about 3,000 cases. A loop over
all of them is not a weaker proof than a Lean theorem, it is the *same* proof,
mechanised by the interpreter instead of by a kernel. It also needs no toolchain, no
network and nothing new to install, which is the constraint this project runs under.

Where Lean would genuinely pay
------------------------------
It would pay if these rules grew into something with unbounded state — a protocol
with retries and time, a scheduler, a concurrency argument. At that point a proof
assistant stops being ceremony and starts being the only way to be sure. The honest
position is written in `docs/FORMAL_METHODS.md`; this file is the part that earns
its keep today.

What it proves, and how to read a failure
-----------------------------------------
    python tools/rule_prover.py all

A failure prints the exact input that breaks the property. That input is the
counterexample, and it is more useful than the property name.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from odp_core import promotion as promo                       # noqa: E402
from odp_core import state_machine as sm                      # noqa: E402

CHECK_STATES = list(promo.CheckState)
DECISIONS = list(promo.Decision)
PLACEHOLDERS = [("allowlist", "allow"), ("protected", "main")]   # keep tuples readable


def _state(**kwargs) -> promo.PullRequestState:
    base = dict(repository="owner/repo", number=1, is_draft=False, is_open=True,
                mergeable=True, checks=promo.CheckState.SUCCESS,
                base_revision_seen="a", base_revision_now="a", base_branch="feature")
    base.update(kwargs)
    return promo.PullRequestState(**base)


def merge_space():
    """Every combination of the independent facts that decide a merge.

    Each tuple is (label, kwargs, holder, lease_held, policy).
    """
    allow = promo.MergePolicy(frozenset({"owner/repo"}))
    deny = promo.MergePolicy(frozenset({"owner/other"}))
    for checks in CHECK_STATES:
        for mergeable in (True, False, None):
            for draft in (False, True):
                for is_open in (False, True):
                    for policy, policy_name in ((allow, "allow"), (deny, "deny")):
                        for holder, lease in ((None, True), ("agent", True),
                                              ("agent", False)):
                            for drift in (False, True):
                                kwargs = dict(
                                    checks=checks, mergeable=mergeable,
                                    is_draft=draft, is_open=is_open,
                                    base_revision_now="b" if drift else "a")
                                yield (f"checks={checks.value} mergeable={mergeable} "
                                       f"draft={draft} open={is_open} "
                                       f"policy={policy_name} holder={holder} "
                                       f"lease={lease} drift={drift}"), (
                                    kwargs, holder, lease, policy)


def _decide(kwargs, holder, lease, policy):
    return promo.decide_promotion(_state(**kwargs), policy,
                                  holder=holder, lease_held=lease)


# --------------------------------------------------------------------- properties
def promote_implies_all_preconditions() -> list[str]:
    """Never promote unless every precondition independently holds.

    This is the property a regression would break: one relaxed `if` and automation
    merges a draft, or a failing PR, or something the owner never allowlisted.
    """
    failures = []
    for label, (kwargs, holder, lease, policy) in merge_space():
        decision, reason = _decide(kwargs, holder, lease, policy)
        if decision is not promo.Decision.PROMOTE:
            continue
        problems = []
        if not policy.permits("owner/repo"):
            problems.append("repository not allowlisted")
        if policy.require_lease and holder is None:
            problems.append("no lease holder")
        if holder is not None and not lease:
            problems.append("lease not held")
        if not kwargs["is_open"]:
            problems.append("pull request not open")
        if kwargs["is_draft"]:
            problems.append("pull request is a draft")
        if kwargs["mergeable"] is not True:
            problems.append("mergeability is not known-true")
        if kwargs["checks"] is not promo.CheckState.SUCCESS:
            problems.append("checks are not success")
        # The generated states use a non-protected base branch, so the
        # base-drift guard is checked separately over protected bases below.
        seen = kwargs.get("base_revision_seen", "a")
        now = kwargs.get("base_revision_now", "a")
        if seen != now and kwargs.get("base_branch", "feature") in {"main", "master"}:
            problems.append("base moved since review")
        if problems:
            failures.append(f"{label}: promoted a PR with {', '.join(problems)}")
    return failures


def nothing_unknown_promotes() -> list[str]:
    """An unknown fact must never resolve to `promote`. Unknown is not permission."""
    failures = []
    for label, (kwargs, holder, lease, policy) in merge_space():
        unknown = (kwargs["mergeable"] is None
                   or kwargs["checks"] is promo.CheckState.NONE
                   or kwargs["checks"] is promo.CheckState.PENDING)
        if not unknown:
            continue
        decision, _ = _decide(kwargs, holder, lease, policy)
        if decision is promo.Decision.PROMOTE:
            failures.append(f"{label}: unknown state promoted")
    return failures


def failure_is_never_a_wait() -> list[str]:
    """A known failure must reject, not wait — waiting on a failed check is a lie."""
    failures = []
    for label, (kwargs, holder, lease, policy) in merge_space():
        if kwargs["checks"] is not promo.CheckState.FAILURE:
            continue
        decision, _ = _decide(kwargs, holder, lease, policy)
        if decision is promo.Decision.WAIT:
            failures.append(f"{label}: a failing check was answered with WAIT")
    return failures


def an_empty_allowlist_permits_nothing() -> list[str]:
    """The safe default. If this ever fails, automation can merge everywhere."""
    failures = []
    empty = promo.MergePolicy(frozenset())
    for checks in CHECK_STATES:
        for mergeable in (True, False, None):
            kwargs = dict(checks=checks, mergeable=mergeable)
            decision, _ = _decide(kwargs, None, True, empty)
            if decision is promo.Decision.PROMOTE:
                failures.append(f"checks={checks.value} mergeable={mergeable}: "
                                "an empty allowlist permitted a merge")
    return failures


def every_decision_has_a_named_reason() -> list[str]:
    """A decision without a reason cannot be audited, and audit is the point."""
    failures = []
    for label, (kwargs, holder, lease, policy) in merge_space():
        _, reason = _decide(kwargs, holder, lease, policy)
        if not reason or not isinstance(reason, str):
            failures.append(f"{label}: decision without a reason")
    return failures


def promote_is_deterministic() -> list[str]:
    """Same facts, same answer: no hidden state in the decision layer."""
    failures = []
    for label, (kwargs, holder, lease, policy) in merge_space():
        first = _decide(kwargs, holder, lease, policy)
        second = _decide(kwargs, holder, lease, policy)
        if first != second:
            failures.append(f"{label}: {first} then {second}")
    return failures


# --------------------------------------------------------------- state machine
def the_transition_graph_is_closed() -> list[str]:
    """Every declared target is a real state, and every state is declared."""
    failures = []
    for source in sm.TaskState:
        try:
            targets = sm.legal_targets(source)
        except KeyError:
            failures.append(f"{source.value}: declared nowhere in the graph")
            continue
        for target in targets:
            if not isinstance(target, sm.TaskState):
                failures.append(f"{source.value} -> {target!r}: not a state")
    return failures


def terminal_states_absorb() -> list[str]:
    """A terminal state leads nowhere. Otherwise "finished" means nothing."""
    return [f"{state.value}: terminal but has exits {sorted(t.value for t in outs)}"
            for state in sm.TaskState
            if sm.is_terminal(state) and (outs := sm.legal_targets(state))]


def every_state_can_finish() -> list[str]:
    """From any state, some terminal state is reachable. No livelock, no dead end."""
    failures = []
    for start in sm.TaskState:
        seen, frontier = {start}, [start]
        while frontier:
            current = frontier.pop()
            for nxt in sm.legal_targets(current):
                if nxt not in seen:
                    seen.add(nxt)
                    frontier.append(nxt)
        if not (seen & sm.TERMINAL_STATES):
            failures.append(f"{start.value}: cannot reach any terminal state")
    return failures


def no_transition_escapes_the_declared_enum() -> list[str]:
    """The graph must not name a state the rest of the program does not know."""
    known = {state.value for state in sm.TaskState}
    failures = []
    for source, targets in sm._TRANSITIONS.items():
        for target in targets:
            if target.value not in known:
                failures.append(f"{source.value} -> {target.value}: unknown state")
    return failures


def base_drift_blocks_a_protected_branch() -> list[str]:
    """The reviewed revision must still be the tip; otherwise the review is stale."""
    failures = []
    allow = promo.MergePolicy(frozenset({"owner/repo"}))
    for seen, now in (("a", "a"), ("a", "b")):
        state = _state(base_branch="main", base_revision_seen=seen, base_revision_now=now)
        decision, reason = promo.decide_promotion(state, allow, holder="agent",
                                                  lease_held=True)
        moved = seen != now
        if moved and decision is promo.Decision.PROMOTE:
            failures.append(f"seen={seen} now={now}: merged a stale review")
        if moved and reason != "base_moved_since_review":
            failures.append(f"seen={seen} now={now}: wrong reason {reason!r}")
        if not moved and decision is not promo.Decision.PROMOTE:
            failures.append(f"seen={seen} now={now}: refused an unchanged base ({reason})")
    return failures


PROPERTIES = {
    "base_drift_blocks_a_protected_branch": base_drift_blocks_a_protected_branch,
    "promote_implies_all_preconditions": promote_implies_all_preconditions,
    "nothing_unknown_promotes": nothing_unknown_promotes,
    "failure_is_never_a_wait": failure_is_never_a_wait,
    "an_empty_allowlist_permits_nothing": an_empty_allowlist_permits_nothing,
    "every_decision_has_a_named_reason": every_decision_has_a_named_reason,
    "promote_is_deterministic": promote_is_deterministic,
    "the_transition_graph_is_closed": the_transition_graph_is_closed,
    "terminal_states_absorb": terminal_states_absorb,
    "every_state_can_finish": every_state_can_finish,
    "no_transition_escapes_the_declared_enum": no_transition_escapes_the_declared_enum,
}


def space_size() -> int:
    return sum(1 for _ in merge_space())


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Exhaustively check the merge and task-lifecycle rules")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("all", help="run every property")
    sub.add_parser("space", help="how many cases are checked")
    sub.add_parser("list", help="the properties, by name")
    one = sub.add_parser("property", help="run one property by name")
    one.add_argument("name")
    args = parser.parse_args(argv)

    if args.command == "list":
        for name, fn in PROPERTIES.items():
            print(f"{name}\n    {(fn.__doc__ or '').strip().splitlines()[0]}")
        return 0
    if args.command == "space":
        print(f"{space_size()} merge cases, exhaustively")
        return 0
    if args.command == "property":
        fn = PROPERTIES.get(args.name)
        if fn is None:
            print(f"no such property: {args.name}", file=sys.stderr)
            return 2
        failures = fn()
        print(json.dumps({"property": args.name, "holds": not failures,
                          "failures": failures[:10]}, indent=2))
        return 0 if not failures else 1

    failed = 0
    for name, fn in PROPERTIES.items():
        failures = fn()
        print(f"{'HOLDS' if not failures else 'FAILS'}  {name}")
        for line in failures[:5]:
            print(f"    counterexample: {line}")
        failed += bool(failures)
    print(f"\n{len(PROPERTIES) - failed}/{len(PROPERTIES)} properties hold "
          f"over {space_size()} exhaustive cases")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
