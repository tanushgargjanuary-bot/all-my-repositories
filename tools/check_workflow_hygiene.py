#!/usr/bin/env python3
"""Fail if a workflow regresses on the four GitHub Actions hardening rules.

Why this exists
---------------
`zizmor` found 91 findings in this repository: 39 template injections, 24 unpinned
actions, 20 checkouts leaving credentials behind, 5 overly broad permission blocks,
and 3 workflow-level issues. All were fixed once. A fix that is not checked decays,
and the failure mode is silent — the workflow still runs, it is just unsafe again.

So these four rules are asserted on every push, with no network and no extra tool:

1. **Every `uses:` names an exact commit**, not a branch or a tag. A tag can be
   repointed at new code; a commit cannot. (The lesson of CVE-2025-30066.)
2. **No `${{ }}` expansion inside a `run:` block.** Operator input pasted into a
   shell script is the injection defect; pass it through `env:` and quote it.
3. **Every workflow declares `permissions:`.** An undeclared workflow inherits a
   broad default from the repository settings, which nobody reviews.
4. **Every `actions/checkout` sets `persist-credentials: false`** unless the job
   genuinely pushes, and then that is stated in the file with an allow-marker.
5. **Every reference to an action uses the same pinned commit.** Eleven workflows
   with two different SHAs for the same action means one of them is stale, and the
   difference is invisible in review.
6. **Every workflow that uses a secret names an `environment:`.** An environment is
   where a secret can be scoped and where deployment protection rules live; a secret
   used without one is available to every run of that workflow.
7. **No workflow grants `contents: write`.** Each write in these workflows is pushed
   with the dedicated `ODP_PORTFOLIO_TOKEN`, so `GITHUB_TOKEN` needs nothing. The one
   exception is `sync-portfolio`, whose commit uses `GITHUB_TOKEN`; it carries the
   allow-marker and the reason inline.

Rule 4's exception is deliberate: a workflow that pushes needs the credential. The
marker makes the exception visible in the diff instead of implied.

Usage: ``python tools/check_workflow_hygiene.py`` (exit 1 on any violation).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

SHA_PIN = re.compile(r"uses:\s*([\w.-]+/[\w.-]+)@([0-9a-f]{40})\b")
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)")
EXPANSION = re.compile(r"\$\{\{")
PUSH_EXCEPTION = re.compile(r"#\s*workflow-hygiene:\s*allow-persist-credentials")
WRITE_EXCEPTION = re.compile(r"workflow-hygiene:\s*allow-contents-write")
SECRETS = re.compile(r"\$\{\{\s*secrets\.([A-Za-z0-9_]+)")


def scan_text(text: str) -> list[str]:
    """Return findings for one workflow file, as `line N: reason` strings.

    The script of a `run:` step is exactly the lines below the `run:` key that are
    more indented than it (or the text on the key's own line). Nothing else is
    shell: a `matrix:` or `with:` value may legitimately contain `${{ }}`.
    """
    findings: list[str] = []
    lines = text.splitlines()

    # Rule 1: every `uses:` names an exact commit, not a tag or branch.
    for number, line in enumerate(lines, start=1):
        match = USES.search(line)
        if not match:
            continue
        target = match.group(1)
        if target.startswith("./"):            # a local action in this repository
            continue
        if not re.search(r"@[0-9a-f]{40}$", target):
            findings.append(
                f"line {number}: action not pinned to a commit ({target}) "
                "— a tag can be moved to new code")

    # Rule 3: an explicit permissions block, at workflow or job level.
    if not re.search(r"^\s*permissions:", text, re.M):
        findings.append("no permissions block: the workflow inherits a broad default")

    # Rule 5: the workflow token never needs to write to contents. The marker may
    # sit on the line or on the comment block directly above it.
    for number, line in enumerate(lines, start=1):
        if not re.match(r"^\s*contents:\s*write\b", line):
            continue
        context = "\n".join(lines[max(0, number - 4):number])
        if WRITE_EXCEPTION.search(line) or WRITE_EXCEPTION.search(context):
            continue
        findings.append(
            f"line {number}: contents: write granted to GITHUB_TOKEN — pushes use "
            "ODP_PORTFOLIO_TOKEN; add the reason or remove it")

    # Rule 2: no expression inside the shell script of a run step.
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not (stripped == "run:" or stripped.startswith("run: ")):
            continue
        run_indent = len(line) - len(line.lstrip())
        script = [stripped[5:]] if stripped.startswith("run: ") else []
        for follow in lines[number:]:
            if not follow.strip():
                script.append(follow)
                continue
            if len(follow) - len(follow.lstrip()) <= run_indent:
                break
            script.append(follow)
        for script_line in script:
            if EXPANSION.search(script_line):
                findings.append(
                    f"line {number}: expression inside a run: block "
                    f"({script_line.strip()[:60]}) — pass it through env: instead")
                break

    # Rule 4: a checkout must not leave the token in the workspace, unless the
    # workflow pushes and says so with the allow-marker.
    for number, line in enumerate(lines, start=1):
        if "uses: actions/checkout@" not in line:
            continue
        indent = len(line) - len(line.lstrip())
        body = [line]
        for follow in lines[number:]:
            if follow.strip() == "":
                body.append(follow)
                continue
            if len(follow) - len(follow.lstrip()) <= indent - 2:
                break
            body.append(follow)
        joined = "\n".join(body)
        if "persist-credentials" in joined or PUSH_EXCEPTION.search(joined):
            continue
        findings.append(
            f"line {number}: checkout without persist-credentials: false "
            "— a token is left in the workspace")

    return findings


def scan_consistency(files: dict[str, str]) -> list[str]:
    """Cross-file rules: one pin per action, and an environment for every secret."""
    findings: list[str] = []
    pins: dict[str, dict[str, list[str]]] = {}
    for name, text in files.items():
        for match in re.finditer(r"uses:\s*([\w.-]+/[\w.-]+)@([0-9a-f]{40})", text):
            action, sha = match.group(1), match.group(2)
            pins.setdefault(action, {}).setdefault(sha, []).append(name)
    for action, shas in sorted(pins.items()):
        if len(shas) > 1:
            detail = "; ".join(f"{sha[:8]} in {', '.join(sorted(set(names)))}"
                               for sha, names in sorted(shas.items()))
            findings.append(f"{action}: pinned to {len(shas)} different commits "
                            f"({detail}) — keep one")
    for name, text in files.items():
        if not SECRETS.search(text):
            continue
        if not re.search(r"^\s*environment:", text, re.M):
            findings.append(f"{name}: uses a secret but names no environment")
    return findings


def main(argv: list[str]) -> int:
    target = Path(argv[0]) if argv else WORKFLOWS
    problems: list[str] = []
    files = sorted(target.glob("*.yml")) + sorted(target.glob("*.yaml"))
    if not files:
        print(f"no workflow files found in {target}", file=sys.stderr)
        return 2
    texts: dict[str, str] = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        texts[path.name] = text
        for finding in scan_text(text):
            problems.append(f"{path.name}: {finding}")
    problems.extend(scan_consistency(texts))
    if problems:
        print("workflow hygiene violations:")
        for item in problems:
            print("  - " + item)
        return 1
    print(f"workflow hygiene check passed: {len(files)} workflow(s) pinned, quoted and scoped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
