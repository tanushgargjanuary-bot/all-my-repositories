"""Turn "Ultron did the wrong thing" into a fix that reaches the running app.

The loop the owner asked for
----------------------------
    owner sees a bug
      -> says it out loud (or drops a note where Ultron can write one)
      -> an agent turns it into a brief with the symptom, the evidence and the
         exact files to look at
      -> the fix lands on Ultron's main
      -> Ultron updates itself from main and verifies the pull

Three of those four steps can be automatic. The fourth cannot, and pretending
otherwise is how you end up with a voice assistant that restarts itself mid
sentence. This module does the first two and the checking part of the third.

Why the restart question matters
--------------------------------
Ultron's own updater (`custom_jarvis/selfupdate.py`) already answers a sharper
question than "is there a new version": *what kind of change is it?*

* a change to `actions/` or `plugins/` is a **leaf**: the running app stages it at
  the next provider reconnect boundary, no restart;
* a change to `core/` or `custom_jarvis/` is **core**: it needs a process restart,
  because Python cannot replace code that is already imported;
* a change to data (skill packs, settings, the tool catalog) is reloaded live.

So `classify` below mirrors that rule exactly. It is how this tool tells the owner
"this fix lands while Ultron is running" versus "this one needs a restart, and a
restart is safe because the session state is in files".

Commands
--------
    python tools/bugfix.py intake BUGS_DIR REPORT      # accept a report, redact it, give it an id
    python tools/bugfix.py brief  BUGS_DIR BUG-0001    # a self-contained brief for an agent
    python tools/bugfix.py classify REPO [--base SHA]  # leaf / core / data for pending changes
    python tools/bugfix.py close  BUGS_DIR BUG-0001 --outcome "what fixed it"
    python tools/bugfix.py list   BUGS_DIR

Exit codes: 0 ok, 2 bad input, 3 no bug reports found, 4 the change needs a restart.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
TEXT_SUFFIXES = {".md", ".txt", ".log", ".json"}
SEVERITIES = ("crash", "wrong-output", "slow", "cosmetic", "unknown")

# Order matters: the first matching rule wins, and "needs a restart" is the safe
# answer whenever the classification is unclear.
LEAF_PREFIXES = ("actions/", "plugins/")
DATA_SUFFIXES = (".json", ".yaml", ".yml", ".toml", ".ini", ".md", ".txt")
CORE_PREFIXES = ("core/", "custom_jarvis/", "main.py", "ui.py", "setup.py")

_SECRET_PATTERNS = (
    (re.compile(r"\b(sk-[A-Za-z0-9]{16,})\b"), "<redacted-key>"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{16,})\b"), "<redacted-token>"),
    (re.compile(r"\b(AIza[0-9A-Za-z_\-]{20,})\b"), "<redacted-key>"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1<redacted>"),
    (re.compile(r"(?i)(api[_-]?key\"?\s*[:=]\s*[\"']?)[^\"'\s,]{8,}"), r"\1<redacted>"),
    (re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b"), "<redacted-blob>"),
)


def redact(text: str) -> str:
    """Remove things that look like credentials before a report is stored or shared.

    A bug report is pasted together in a hurry, and a stack trace or a settings
    dump can carry a key. The report is worth less than the key.
    """
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


@dataclass
class Report:
    id: str = ""
    title: str = ""
    severity: str = "unknown"
    symptom: str = ""
    steps: str = ""
    expected: str = ""
    evidence: str = ""
    status: str = "open"
    opened: str = ""
    outcome: str = ""
    files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "severity": self.severity,
            "symptom": self.symptom, "steps": self.steps, "expected": self.expected,
            "evidence": self.evidence, "status": self.status, "opened": self.opened,
            "outcome": self.outcome, "files": self.files,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fsafe(text: str, limit: int = 4000) -> str:
    return redact(text or "").strip()[:limit]


def slug(text: str, limit: int = 48) -> str:
    """A short, readable, filesystem-safe title from free text."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip()).strip("-").lower()
    return (cleaned[:limit].rstrip("-") or "bug")


def read_report(source: Path) -> Report:
    """Read a report written as JSON or as plain text. Never raises on shape."""
    raw = source.read_text(encoding="utf-8", errors="replace")
    if source.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ValueError(f"{source.name} is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"{source.name} must contain a JSON object")
        report = Report(
            title=_fsafe(str(data.get("title", "")), 200),
            severity=str(data.get("severity", "unknown")).lower(),
            symptom=_fsafe(str(data.get("symptom", ""))),
            steps=_fsafe(str(data.get("steps", ""))),
            expected=_fsafe(str(data.get("expected", ""))),
            evidence=_fsafe(str(data.get("evidence", ""))),
            files=[str(f) for f in data.get("files", []) if isinstance(f, str)][:20],
        )
    else:
        first = next((line.strip() for line in raw.splitlines() if line.strip()), "")
        report = Report(title=_fsafe(first.lstrip("# ").strip(), 200),
                        symptom=_fsafe(raw))
    if report.severity not in SEVERITIES:
        report.severity = "unknown"
    if not report.title:
        report.title = "untitled report"
    if not report.symptom:
        raise ValueError(f"{source.name} says nothing about what went wrong")
    return report


def next_id(bugs_dir: Path) -> str:
    """The next free BUG-000N, so an id is never reused after a close."""
    highest = 0
    for path in bugs_dir.glob("BUG-*.md"):
        match = re.match(r"BUG-(\d+)", path.name)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"BUG-{highest + 1:04d}"


def intake(bugs_dir: Path, source: Path) -> tuple[Report, Path]:
    """Accept a report: redact it, number it, and store it as one readable file."""
    if not source.is_file():
        raise ValueError(f"no such report: {source}")
    report = read_report(source)
    bugs_dir.mkdir(parents=True, exist_ok=True)
    report.id = next_id(bugs_dir)
    report.opened = _now()
    path = bugs_dir / f"{report.id}-{slug(report.title)}.md"
    path.write_text(render(report), encoding="utf-8")
    return report, path


def render(report: Report) -> str:
    """One report as a Markdown file a human and an agent can both read."""
    lines = [
        f"# {report.id} — {report.title}",
        "",
        f"- status: {report.status}",
        f"- severity: {report.severity}",
        f"- opened: {report.opened}",
    ]
    if report.files:
        lines.append(f"- suspected files: {', '.join(report.files)}")
    for label, value in (("What happens", report.symptom),
                         ("Steps", report.steps),
                         ("Expected", report.expected),
                         ("Evidence", report.evidence)):
        if value:
            lines += ["", f"## {label}", "", value]
    if report.outcome:
        lines += ["", "## Outcome", "", report.outcome]
    return "\n".join(lines) + "\n"


def parse(path: Path) -> Report:
    """Read back a stored report. Unreadable sections are empty, never fatal."""
    text = path.read_text(encoding="utf-8", errors="replace")
    report = Report()
    match = re.match(r"#\s+(BUG-\d+)\s+—\s+(.*)", text)
    if match:
        report.id, report.title = match.group(1), match.group(2).strip()
    else:
        report.id, report.title = path.stem, path.stem
    for label, attr in (("status", "status"), ("severity", "severity"),
                        ("opened", "opened")):
        found = re.search(rf"- {label}: (.*)", text)
        if found:
            setattr(report, attr, found.group(1).strip())
    found = re.search(r"- suspected files: (.*)", text)
    if found:
        report.files = [part.strip() for part in found.group(1).split(",") if part.strip()]
    for label, attr in (("What happens", "symptom"), ("Steps", "steps"),
                        ("Expected", "expected"), ("Evidence", "evidence"),
                        ("Outcome", "outcome")):
        found = re.search(rf"## {label}\n\n(.*?)(?=\n## |\Z)", text, re.S)
        if found:
            setattr(report, attr, found.group(1).strip())
    return report


def find(bugs_dir: Path, bug_id: str) -> Path:
    """The file for one id, or a clear error naming what does exist."""
    matches = sorted(bugs_dir.glob(f"{bug_id}-*.md")) or sorted(bugs_dir.glob(f"{bug_id}.md"))
    if not matches:
        known = ", ".join(sorted(p.stem.split("-")[0] + "-" + p.stem.split("-")[1]
                                 for p in bugs_dir.glob("BUG-*.md") if "-" in p.stem))
        raise ValueError(f"no report called {bug_id}"
                         + (f" (known: {known})" if known else " (the inbox is empty)"))
    return matches[0]


def classify_changes(files: list[str]) -> dict:
    """Say what kind of update a set of changed files is, using Ultron's own rule.

    The answer is deliberately conservative: anything unrecognised counts as core,
    because telling the owner "no restart needed" and being wrong is the worse
    mistake.
    """
    leaf, core, data = [], [], []
    for raw in files:
        name = (raw or "").replace("\\", "/").strip()
        if not name:
            continue
        if name.startswith(LEAF_PREFIXES) and name.endswith(".py"):
            leaf.append(name)
        elif name.lower().endswith(DATA_SUFFIXES):
            data.append(name)
        else:
            core.append(name)
    if core:
        verdict, exit_code = "restart", 4
        note = ("Core code changed, so a restart is required before the fix runs. "
                "The session survives it: state lives in files, not in memory.")
    elif leaf:
        verdict, exit_code = "hot", 0
        note = ("Only action/plugin files changed: Ultron stages them at the next "
                "reconnect boundary. No restart needed.")
    elif data:
        verdict, exit_code = "reload", 0
        note = "Only data changed: it is read from disk on demand and takes effect live."
    else:
        verdict, exit_code = "nothing", 0
        note = "No changed files were found."
    return {"verdict": verdict, "exit_code": exit_code, "note": note,
            "leaf": leaf, "core": core, "data": data,
            "requires_restart": bool(core)}


def _git(repo: Path, *args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                              text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return done.returncode, done.stdout.strip()


def changed_files(repo: Path, base: str = "") -> list[str]:
    """Files changed since `base`, or the uncommitted ones when no base is given.

    Paths come from `--name-only` and `ls-files --others`, never from porcelain:
    porcelain lines start with a status column that may itself be a space, which
    any output-stripping turns into a truncated path ("actions/x.py" -> "ctions/x.py").
    """
    names: list[str] = []
    if base:
        code, out = _git(repo, "diff", "--name-only", f"{base}..HEAD")
        if code == 0:
            names = out.splitlines()
    else:
        for args in (("diff", "--name-only", "HEAD"),
                     ("ls-files", "--others", "--exclude-standard")):
            code, out = _git(repo, *args)
            if code == 0:
                names.extend(out.splitlines())
    seen, ordered = set(), []
    for name in names:
        name = name.strip()
        if name and name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def parse_check(repo: Path) -> dict:
    """The same cheap proof Ultron runs on a pull: does every module still parse."""
    broken, count = [], 0
    for path in sorted(Path(repo).rglob("*.py")):
        if any(part in {"__pycache__", ".venv", ".git", "node_modules"} for part in path.parts):
            continue
        count += 1
        try:
            compile(path.read_text(encoding="utf-8", errors="replace"), str(path), "exec")
        except SyntaxError as error:
            broken.append(f"{path.relative_to(repo)}:{error.lineno}")
        except (OSError, ValueError):
            continue
    return {"ok": not broken, "count": count, "broken": broken[:10]}


def brief(bugs_dir: Path, bug_id: str, *, repo_hint: str = "ULTRON") -> str:
    """A self-contained task description for an agent that has no conversation history."""
    report = parse(find(bugs_dir, bug_id))
    lines = [
        f"# Fix task: {report.id} — {report.title}",
        "",
        "You are fixing a bug in an existing program. You have no chat history;",
        "everything you need is below and in the repository.",
        "",
        f"- repository: {repo_hint}",
        f"- severity: {report.severity}",
        f"- reported: {report.opened}",
    ]
    if report.files:
        lines.append(f"- start here: {', '.join(report.files)}")
    lines += ["", "## The bug", "", report.symptom]
    if report.steps:
        lines += ["", "## How to reproduce", "", report.steps]
    if report.expected:
        lines += ["", "## What should happen", "", report.expected]
    if report.evidence:
        lines += ["", "## Evidence", "", report.evidence]
    lines += [
        "",
        "## Rules that this codebase enforces",
        "",
        "- Do not touch Qt widgets from a worker thread: code in `actions/` and",
        "  `plugins/` must never create a `QWidget`, `QApplication` or `QThread`.",
        "- Change as little as possible. No refactor that the bug does not need.",
        "- Every claim needs evidence: a command you ran and its output.",
        "",
        "## Definition of done",
        "",
        "1. A test or a reproduction that fails before the change and passes after.",
        "2. Every `.py` file still parses (a cheap proof, not a substitute for tests).",
        "3. `python tools/bugfix.py classify REPO --base <sha>` reports the restart",
        "   consequence of the change, so the owner knows what to expect.",
        f"4. `python tools/bugfix.py close BUGS_DIR {report.id} --outcome \"...\"`.",
    ]
    return "\n".join(lines) + "\n"


def close(bugs_dir: Path, bug_id: str, outcome: str) -> Path:
    """Record how it ended. A bug closed without an outcome teaches nobody."""
    path = find(bugs_dir, bug_id)
    report = parse(path)
    report.status = "closed"
    report.outcome = _fsafe(outcome) or "closed without a recorded outcome"
    path.write_text(render(report), encoding="utf-8")
    return path


def list_reports(bugs_dir: Path) -> list[Report]:
    return [parse(path) for path in sorted(bugs_dir.glob("BUG-*.md"))]


def _digest(text: str) -> str:
    """A short stable fingerprint, useful for spotting the same bug twice."""
    return hashlib.sha256(slug(text).encode("utf-8")).hexdigest()[:8]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Turn a spoken bug report into a fix that reaches Ultron")
    sub = parser.add_subparsers(dest="command", required=True)

    take = sub.add_parser("intake", help="accept a report and give it an id")
    take.add_argument("bugs_dir")
    take.add_argument("report")

    make = sub.add_parser("brief", help="write a self-contained fix task")
    make.add_argument("bugs_dir")
    make.add_argument("bug_id")
    make.add_argument("--repo-hint", default="ULTRON")

    klass = sub.add_parser("classify", help="leaf / core / data for pending changes")
    klass.add_argument("repo")
    klass.add_argument("--base", default="",
                       help="commit to compare against; default is the uncommitted diff")

    shut = sub.add_parser("close", help="record the outcome")
    shut.add_argument("bugs_dir")
    shut.add_argument("bug_id")
    shut.add_argument("--outcome", default="")

    show = sub.add_parser("list", help="every report and its status")
    show.add_argument("bugs_dir")

    args = parser.parse_args(argv)
    try:
        if args.command == "intake":
            report, path = intake(Path(args.bugs_dir).expanduser(), Path(args.report))
            print(f"{report.id}  {report.title}")
            print(f"written: {path}")
            print(f"fingerprint: {_digest(report.title)}")
            return 0
        if args.command == "brief":
            print(brief(Path(args.bugs_dir).expanduser(), args.bug_id,
                        repo_hint=args.repo_hint))
            return 0
        if args.command == "classify":
            repo = Path(args.repo).expanduser()
            files = changed_files(repo, args.base)
            result = classify_changes(files)
            result["files"] = files[:200]
            print(json.dumps(result, indent=2))
            check = parse_check(repo)
            print(f"\nparse check: {check['count']} module(s), "
                  + ("all parse" if check["ok"] else "broken: " + ", ".join(check["broken"])))
            return result["exit_code"] if result["files"] else 0
        if args.command == "close":
            path = close(Path(args.bugs_dir).expanduser(), args.bug_id, args.outcome)
            print(f"closed: {path}")
            return 0
        reports = list_reports(Path(args.bugs_dir).expanduser())
        if not reports:
            print("no bug reports yet")
            return 3
        for report in reports:
            print(f"{report.id}  {report.status:6}  {report.severity:12}  {report.title}")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
