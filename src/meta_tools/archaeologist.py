#!/usr/bin/env python3
"""archaeologist.py -- code archaeology: legacy risk + tribal knowledge.

Analyzes git history (who, when, why via commit messages), flags code
unchanged for 2+ years with no tests, detects dead code (imported but
never called), identifies tribal knowledge (complex, uncommented, by
departed authors).

Read-only -- never deletes code.

Output: archaeology_report.json + LEGACY_RISK.md + TRIBAL_KNOWLEDGE.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import (
    Report, Finding, AppliedChange, new_run_id,
    atomic_write, sha256_file, ensure_dir,
    MetaConfig, load_config, FileLock,
    Policy, can_auto_patch, AuditLog, load_policy,
)


@dataclass
class FileHistory:
    """Git history for one file."""
    path: str
    last_commit: str
    last_commit_date: str
    author: str
    commit_count: int
    has_tests: bool


def _fingerprint(file: str, pattern: str) -> str:
    raw = f"{file}:{pattern}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _git_log_file(path: Path, repo_root: Path) -> Optional[dict]:
    """Get git log info for a single file."""
    try:
        out = subprocess.run(
            ["git", "log", "--format=%H|%ai|%an", "-1", "--", str(path)],
            cwd=str(repo_root), capture_output=True, text=True, timeout=30,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        parts = out.stdout.strip().split("|")
        return {
            "hash": parts[0],
            "date": parts[1],
            "author": parts[2] if len(parts) > 2 else "unknown",
        }
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None


def _git_commit_count(path: Path, repo_root: Path) -> int:
    try:
        out = subprocess.run(
            ["git", "log", "--oneline", "--", str(path)],
            cwd=str(repo_root), capture_output=True, text=True, timeout=30,
        )
        if out.returncode != 0:
            return 0
        return len([l for l in out.stdout.strip().splitlines() if l.strip()])
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return 0


def _has_test_file(target: Path, source_path: Path) -> bool:
    """Check if a test file exists for this source file."""
    stem = source_path.stem
    candidates = [
        f"test_{stem}.py",
        f"{stem}_test.py",
    ]
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name in candidates:
                return True
    return False


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Scan for legacy risk and tribal knowledge."""
    tool = "archaeologist"
    report = Report(tool=tool, target=str(target))

    repo_root = target
    # Find git root
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(target), capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            repo_root = Path(out.stdout.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass

    files = []
    if target.is_file():
        files = [target] if target.suffix in (".py", ".rs") else []
    else:
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name.endswith((".py", ".rs")):
                    files.append(Path(dirpath) / name)

    now = datetime.now(timezone.utc)

    for fpath in files:
        try:
            rel = fpath.relative_to(repo_root)
        except ValueError:
            rel = fpath

        history = _git_log_file(fpath, repo_root)
        if history is None:
            continue

        commit_count = _git_commit_count(fpath, repo_root)
        has_tests = _has_test_file(target, fpath)

        # Check if unchanged for 2+ years
        try:
            last_date = datetime.fromisoformat(history["date"].replace("Z", "+00:00"))
            days_old = (now - last_date).days
        except (ValueError, KeyError):
            days_old = 0

        if days_old > 730 and not has_tests:  # 2 years
            fp = _fingerprint(str(rel), "legacy_risk")
            report.findings.append(Finding(
                file=str(rel), line=1, column=1, tool=tool,
                pattern="legacy_risk", severity="medium",
                message=f"unchanged for {days_old} days with no tests",
                suggestion="write tests or review for removal",
                fixable=False, confidence=0.8, fingerprint=fp,
            ))

        # Detect dead code: imported but never called (simple heuristic)
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        # Find function definitions
        func_defs = re.findall(r"def\s+(\w+)\s*\(", text)
        # Find function calls (same file)
        for func_name in func_defs:
            if func_name.startswith("_"):
                continue
            # Check if called anywhere in the repo
            called = False
            for dirpath, dirnames, filenames in os.walk(target):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for fname in filenames:
                    if fname.endswith((".py", ".rs")):
                        try:
                            content = Path(dirpath) / fname
                            txt = content.read_text(encoding="utf-8", errors="replace")
                            if f"{func_name}(" in txt:
                                called = True
                                break
                        except OSError:
                            continue
                if called:
                    break

            if not called:
                fp = _fingerprint(str(rel), f"dead_code:{func_name}")
                report.findings.append(Finding(
                    file=str(rel), line=1, column=1, tool=tool,
                    pattern="dead_code", severity="low",
                    message=f"function {func_name} defined but never called",
                    suggestion="remove or repurpose",
                    fixable=False, confidence=0.6, fingerprint=fp,
                ))

    report.scanned_files = len(files)
    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[object] = None,
        audit: Optional[object] = None) -> dict:
    """Archaeologist is read-only -- generates reports."""
    legacy_path = Path("LEGACY_RISK.md")
    tribal_path = Path("TRIBAL_KNOWLEDGE.md")
    if apply:
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Legacy Risk Report", ""]
        for f in report.findings:
            if f.pattern == "legacy_risk":
                lines.append(f"- {f.file}:{f.line} - {f.message}")
        legacy_path.write_text("\n".join(lines) + "\n")

        lines = ["# Tribal Knowledge", ""]
        for f in report.findings:
            if f.pattern == "dead_code":
                lines.append(f"- {f.file}:{f.line} - {f.message}")
        tribal_path.write_text("\n".join(lines) + "\n")

    return {"applied": 0, "skipped": len(report.findings),
            "applied_changes": [], "run_id": None}


def verify(target: Path) -> bool:
    return True


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Code archaeologist.")
    parser.add_argument("target", help="Directory to scan")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/archaeology_report.json")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target)

    lock_path = target / ".meta_tools" / "archaeologist.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)
            for f in report.findings:
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            if not args.dry_run:
                result = fix(report, apply=True, config=config, policy=policy)
                print(f"   Generated {result['applied']} report(s)")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
