#!/usr/bin/env python3
"""Score recorded check outcomes: stable, broken, flaky, changed, insufficient.

Flakiness folklore ("that test is just flaky") hides two different facts:
a check that flips pass/fail is *flaky* (quarantine it, with receipts), while
a check that flips exactly once is *changed* (probably a regression or a
real fix — investigate, do not quarantine). This tool separates them from
recorded outcome history, deterministically:

- ``insufficient``: fewer than 5 recorded runs — no verdict is honest yet.
- ``stable``: no failures recorded.
- ``broken``: no passes recorded — consistently failing is a real failure,
  not flake.
- ``changed``: mixed outcomes with exactly 1 transition (pass…pass →
  fail…fail or the reverse) — a step change, not flake.
- ``flaky``: mixed outcomes with ≥ 2 transitions. **Quarantine** is
  recommended at ≥ 3 transitions, with the counts as the receipt.

Input is JSON: either ``{"check_name": [true, ...], ...}`` or a list of
``{"name": ..., "outcomes": [...]}`` objects. Standard library only.

Usage::

    python tools/flake_score.py HISTORY.json [--format text|json]

Exit codes: 0 no quarantine recommended, 1 quarantine recommended for at
least one check, 2 input/parse error.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

MIN_RUNS = 5
QUARANTINE_TRANSITIONS = 3


@dataclass(frozen=True)
class FlakeScore:
    name: str
    runs: int
    passes: int
    failures: int
    transitions: int
    verdict: str  # insufficient | stable | broken | changed | flaky
    quarantine: bool
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "runs": self.runs, "passes": self.passes,
                "failures": self.failures, "transitions": self.transitions,
                "verdict": self.verdict, "quarantine": self.quarantine,
                "reason": self.reason}


def count_transitions(outcomes: list[bool]) -> int:
    return sum(1 for prev, cur in zip(outcomes, outcomes[1:], strict=False) if prev != cur)


def score_history(name: str, outcomes: list[bool]) -> FlakeScore:
    """Classify one check's boolean outcome history (order matters)."""
    runs = len(outcomes)
    passes = sum(1 for outcome in outcomes if outcome)
    failures = runs - passes
    transitions = count_transitions(outcomes)
    if runs < MIN_RUNS:
        return FlakeScore(name, runs, passes, failures, transitions, "insufficient",
                          False, f"only {runs} recorded run(s); need >= {MIN_RUNS}")
    if failures == 0:
        return FlakeScore(name, runs, passes, failures, transitions, "stable",
                          False, "no failures in recorded history")
    if passes == 0:
        return FlakeScore(name, runs, passes, failures, transitions, "broken",
                          False, "no passes in recorded history; consistent failure")
    if transitions == 1:
        return FlakeScore(name, runs, passes, failures, transitions, "changed",
                          False, "single transition: step change, not flake; investigate")
    quarantine = transitions >= QUARANTINE_TRANSITIONS
    return FlakeScore(name, runs, passes, failures, transitions, "flaky", quarantine,
                      f"mixed outcomes with {transitions} transitions"
                      + ("; quarantine recommended" if quarantine
                         else "; watch, below quarantine threshold"))


def parse_history(data: object) -> dict[str, list[bool]]:
    """Normalise the accepted JSON shapes into {name: [bool, ...]}.

    Raises ValueError on any shape violation — malformed history must be a
    loud error, never a silent empty verdict.
    """
    histories: dict[str, list[bool]] = {}
    if isinstance(data, dict):
        items = data.items()
        for name, outcomes in items:
            histories[str(name)] = _validate(name, outcomes)
        return histories
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict) or "name" not in entry or "outcomes" not in entry:
                raise ValueError("list entries must be objects with 'name' and 'outcomes'")
            histories[str(entry["name"])] = _validate(str(entry["name"]), entry["outcomes"])
        return histories
    raise ValueError("history JSON must be an object map or a list of named entries")


def _validate(name: str, outcomes: object) -> list[bool]:
    if not isinstance(outcomes, list) or not all(isinstance(o, bool) for o in outcomes):
        raise ValueError(f"history for {name!r} must be a list of booleans")
    return list(outcomes)


def score_all(histories: dict[str, list[bool]]) -> list[FlakeScore]:
    return [score_history(name, histories[name]) for name in sorted(histories)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("history", type=Path, help="JSON outcome history file")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.history.read_text(encoding="utf-8"))
        histories = parse_history(data)
    except (OSError, ValueError) as exc:
        print(f"flake_score: invalid history input: {exc}", file=sys.stderr)
        return 2
    scores = score_all(histories)
    quarantine = [s for s in scores if s.quarantine]
    if args.format == "json":
        print(json.dumps({"checks": [s.to_dict() for s in scores],
                          "quarantine": [s.name for s in quarantine]},
                         indent=2, sort_keys=True))
    else:
        for score in scores:
            tag = " QUARANTINE" if score.quarantine else ""
            print(f"[{score.verdict.upper()}{tag}] {score.name}: "
                  f"{score.passes}/{score.runs} pass, {score.transitions} transition(s) — "
                  f"{score.reason}")
        print(f"flake_score: {len(scores)} check(s), {len(quarantine)} quarantine(s) "
              "recommended")
    return 1 if quarantine else 0


if __name__ == "__main__":
    raise SystemExit(main())
