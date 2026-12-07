#!/usr/bin/env python3
"""Fail if a workflow reintroduces an ungated merge, force-push or repo delete.

The fleet workflows act on other repositories with a broad token. Two habits are
banned by policy (ADR 0009) because they bypass every control in this repo:

* ``gh pr merge`` — merging must go through ``tools/promote.py``, which checks
  the allowlist, the lease and the checks.
* bare ``git push --force`` — use ``--force-with-lease`` so another writer's work
  is never silently overwritten.
* ``gh repo delete`` — repository deletion is owner-only, always.

Usage: ``python tools/check_workflow_safety.py`` (exit 1 on any violation).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

FORBIDDEN = (
    (re.compile(r"\bgh\s+pr\s+merge\b"), "gh pr merge (use tools/promote.py)"),
    (re.compile(r"\bgh\s+repo\s+delete\b"), "gh repo delete (owner-only)"),
    (re.compile(r"git\s+push\b[^\n]*\s--force(?![-\w])"), "git push --force (use --force-with-lease)"),
)


def scan(text: str) -> list[str]:
    findings = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue  # policy notes are allowed to name the banned commands
        for pattern, label in FORBIDDEN:
            if pattern.search(line):
                findings.append(f"line {line_no}: {label}")
    return findings


def main() -> int:
    problems: list[str] = []
    for path in sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml")):
        for finding in scan(path.read_text(encoding="utf-8")):
            problems.append(f"{path.name}: {finding}")
    if problems:
        print("unsafe workflow command found:")
        for item in problems:
            print("  - " + item)
        return 1
    print("workflow safety check passed: no ungated merges, force-pushes or deletes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
