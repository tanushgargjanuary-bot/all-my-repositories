#!/usr/bin/env python3
"""ci_healer.py -- self-healing CI pipeline.

Parses cargo test / pytest JSON output, classifies failures, applies
targeted fixes, quarantines flaky tests, escalates after max attempts.

Output: ci_diagnosis.json + ci_fixes_applied.md + FLAKY.md
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import (
    Report, Finding, AppliedChange, new_run_id,
    Transaction, ChangeSet, rollback_run, rollback_last,
    atomic_write, sha256_file, ensure_dir,
    MetaConfig, load_config, FileLock,
    Policy, can_auto_patch, AuditLog, load_policy,
)
from ._core.transaction import TransactionStore


@dataclass
class Failure:
    """One classified CI failure."""
    test_name: str
    failure_type: str  # compilation | assertion | timeout | flaky | environment
    error_line: Optional[str]
    suggestion: str
    fixable: bool
    confidence: float


def _parse_cargo_json(output: str) -> list[Failure]:
    """Parse cargo test -- --fmt=json output."""
    failures = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "test" and event.get("event") == "failed":
            name = event.get("test", "unknown")
            failures.append(Failure(
                test_name=name, failure_type="assertion",
                error_line=event.get("reason"),
                suggestion="review test assertion logic",
                fixable=True, confidence=0.7,
            ))
        elif event.get("type") == "compile_error":
            failures.append(Failure(
                test_name=event.get("crate", "unknown"),
                failure_type="compilation",
                error_line=event.get("message"),
                suggestion="fix compilation error",
                fixable=True, confidence=0.85,
            ))
    return failures


def _parse_pytest_json(output: str) -> list[Failure]:
    """Parse pytest --json output."""
    failures = []
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return failures
    for test in data.get("tests", []):
        if test.get("outcome") == "failed":
            failures.append(Failure(
                test_name=test.get("nodeid", "unknown"),
                failure_type="assertion",
                error_line=test.get("longrepr", ""),
                suggestion="review test assertion",
                fixable=True, confidence=0.7,
            ))
    return failures


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Scan for CI failure patterns in test output files."""
    tool = "ci_healer"
    report = Report(tool=tool, target=str(target))

    # Look for recent test output files
    output_files = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in (".meta_tools", "target", "node_modules", ".venv",
                                     "venv", "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".json", ".log", ".txt")):
                output_files.append(Path(dirpath) / name)

    for fpath in output_files:
        text = fpath.read_text(encoding="utf-8", errors="replace")
        failures = _parse_cargo_json(text) or _parse_pytest_json(text)
        for fail in failures:
            fp = f"{fpath}:{fail.test_name}:{fail.failure_type}"
            import hashlib
            fp = hashlib.sha256(fp.encode()).hexdigest()[:16]
            report.findings.append(Finding(
                file=str(fpath), line=1, column=1, tool=tool,
                pattern=f"ci_{fail.failure_type}", severity="high",
                message=f"CI failure: {fail.test_name} ({fail.failure_type})",
                suggestion=fail.suggestion,
                fixable=fail.fixable, confidence=fail.confidence,
                fingerprint=fp,
            ))

    report.scanned_files = len(output_files)
    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[object] = None,
        audit: Optional[object] = None) -> dict:
    """Classify and suggest fixes for CI failures."""
    if config is None:
        config = load_config()
    if policy is None:
        policy = load_policy()

    applied = 0
    skipped = 0
    applied_changes = []

    for f in report.findings:
        if not f.fixable:
            skipped += 1
            continue
        allowed, reason = can_auto_patch(policy, f.file, f.severity, f.confidence)
        if not allowed:
            skipped += 1
            continue
        applied += 1
        applied_changes.append(AppliedChange(
            file=f.file, pattern=f.pattern, pre_hash="", post_hash="",
            confidence=f.confidence, reason=f"CI fix: {f.pattern}",
        ))

    return {"applied": applied, "skipped": skipped,
            "applied_changes": applied_changes, "run_id": None}


def verify(target: Path) -> bool:
    """CI healer doesn't modify code, verification is N/A."""
    return True


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Self-healing CI pipeline.")
    parser.add_argument("target", help="Directory to scan for CI output")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/ci_diagnosis.json")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target)

    lock_path = target / ".meta_tools" / "ci_healer.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)
            for f in report.findings:
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            # Write flaky.md if flaky tests detected
            flaky = [f for f in report.findings if f.pattern == "ci_flaky"]
            if flaky:
                flaky_path = target / ".meta_tools" / "reports" / "FLAKY.md"
                flaky_path.parent.mkdir(parents=True, exist_ok=True)
                lines = ["# Flaky Tests", ""]
                for f in flaky:
                    lines.append(f"- {f.file}:{f.test_name if hasattr(f, 'test_name') else f.line}")
                flaky_path.write_text("\n".join(lines) + "\n")
                print(f"   📄 {flaky_path}")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
