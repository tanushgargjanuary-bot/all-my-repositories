#!/usr/bin/env python3
"""cargo_check.py -- Rust compiler error meta-tool.

Runs `cargo check --tests --workspace` and parses rustc error output
(E0308, E0277, E0599, etc.) into meta-tools findings. Integrates compiler
errors into the self-healing loop so type mismatches are caught before
tests run.

Output: cargo_check_report.json + CARGO_CHECK_FIXES.md

This is the tool that should have caught the nonce/provenance E0308
errors before they reached `cargo test --workspace`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import (
    Report, Finding, AppliedChange, new_run_id,
    atomic_write, sha256_file, ensure_dir,
    MetaConfig, load_config, FileLock,
    Policy, can_auto_patch, AuditLog, load_policy,
)
from ._core.transaction import TransactionStore


@dataclass
class RustError:
    """One parsed rustc error."""
    code: str          # E0308, E0277, E0599, etc.
    file: str
    line: int
    column: int
    message: str
    suggestion: str
    span: str          # the offending code span


def _fingerprint(file: str, line: int, code: str) -> str:
    raw = f"{file}:{line}:{code}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _parse_rustc_errors(output: str) -> list[RustError]:
    """Parse rustc JSON or human-readable error output."""
    errors = []

    # Try JSON first (cargo --message-format=json)
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("reason") != "compiler-message":
            continue
        message = event.get("message", {})
        if message.get("level") != "error":
            continue
        code = message.get("code", {}).get("code", "unknown")
        spans = message.get("spans", [])
        for span in spans:
            errors.append(RustError(
                code=code,
                file=span.get("file_name", "unknown"),
                line=span.get("line_start", 0),
                column=span.get("col_start", 0),
                message=message.get("message", ""),
                suggestion="",
                span=span.get("label", ""),
            ))

    if errors:
        return errors

    # Fallback: parse human-readable output
    # Pattern: error[E0308]: mismatched types
    #   --> file.rs:10:5
    #    |
    # 10 |     expr
    #    |    ^^^^^ expected type, found different
    error_blocks = re.split(r'\nerror\[(E\d+)\]:', output)
    for i in range(1, len(error_blocks), 2):
        code = error_blocks[i]
        block = error_blocks[i + 1] if i + 1 < len(error_blocks) else ""
        # First line after code is the message
        first_line = block.split("\n")[0].strip()
        message = first_line if first_line else f"error {code}"
        # Find file:line
        loc_match = re.search(r"-->\s*([^:]+):(\d+):(\d+)", block)
        if loc_match:
            file = loc_match.group(1)
            line = int(loc_match.group(2))
            column = int(loc_match.group(3))
        else:
            file = "unknown"
            line = 0
            column = 0
        errors.append(RustError(
            code=code, file=file, line=line, column=column,
            message=message, suggestion="", span="",
        ))

    return errors


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Run cargo check --tests --workspace and parse errors."""
    tool = "cargo_check"
    report = Report(tool=tool, target=str(target))

    # Find workspace root (Cargo.toml at top level)
    workspace_root = target
    if target.is_file():
        workspace_root = target.parent

    cargo_toml = workspace_root / "Cargo.toml"
    if not cargo_toml.exists():
        report.findings.append(Finding(
            file=str(workspace_root), line=1, column=1, tool=tool,
            pattern="no_cargo_toml", severity="critical",
            message="No Cargo.toml found at workspace root",
            suggestion="run from the repository root containing Cargo.toml",
            fixable=False, confidence=1.0,
            fingerprint=_fingerprint(str(workspace_root), 1, "no_cargo_toml"),
        ))
        report.scanned_files = 1
        return report

    # Run cargo check --tests --workspace with JSON output
    import time
    start = time.time()
    try:
        proc = subprocess.run(
            ["cargo", "check", "--tests", "--workspace",
             "--message-format=json"],
            cwd=str(workspace_root),
            capture_output=True, text=True, timeout=600,
        )
        duration = int((time.time() - start) * 1000)
        output = proc.stdout + "\n" + proc.stderr

        errors = _parse_rustc_errors(output)

        for err in errors:
            fp = _fingerprint(err.file, err.line, err.code)
            severity = "critical" if err.code in ("E0308", "E0277") else "high"
            report.findings.append(Finding(
                file=err.file, line=err.line, column=err.column, tool=tool,
                pattern=f"rustc_{err.code}", severity=severity,
                message=err.message,
                suggestion=err.suggestion or f"fix rustc {err.code}: {err.message}",
                fixable=False, confidence=0.95, fingerprint=fp,
                review_required=True,  # Rust fixes need human review
            ))

        # Also capture warnings
        warnings = re.findall(r"warning: (.+)", output)
        warning_count = len(warnings)

        report.scanned_files = 1  # workspace-level check
        report.findings.append(Finding(
            file=str(cargo_toml), line=1, column=1, tool=tool,
            pattern="check_summary", severity="info",
            message=f"cargo check --tests: {len(errors)} error(s), {warning_count} warning(s)",
            suggestion="fix errors above before running cargo test",
            fixable=False, confidence=1.0,
            fingerprint=_fingerprint(str(cargo_toml), 1, "check_summary"),
        ))

    except subprocess.TimeoutExpired:
        report.findings.append(Finding(
            file=str(cargo_toml), line=1, column=1, tool=tool,
            pattern="check_timeout", severity="critical",
            message="cargo check --tests timed out after 10 minutes",
            suggestion="increase timeout or check for infinite compilation",
            fixable=False, confidence=1.0,
            fingerprint=_fingerprint(str(cargo_toml), 1, "check_timeout"),
        ))
    except FileNotFoundError:
        report.findings.append(Finding(
            file=str(cargo_toml), line=1, column=1, tool=tool,
            pattern="cargo_not_found", severity="critical",
            message="cargo not found on PATH",
            suggestion="install Rust toolchain",
            fixable=False, confidence=1.0,
            fingerprint=_fingerprint(str(cargo_toml), 1, "cargo_not_found"),
        ))

    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[object] = None,
        audit: Optional[object] = None) -> dict:
    """cargo_check is read-only — reports errors, doesn't auto-fix Rust."""
    return {"applied": 0, "skipped": len(report.findings),
            "applied_changes": [], "run_id": None}


def verify(target: Path) -> bool:
    """Run cargo check --tests and return True if clean."""
    workspace_root = target
    if target.is_file():
        workspace_root = target.parent
    try:
        proc = subprocess.run(
            ["cargo", "check", "--tests", "--workspace"],
            cwd=str(workspace_root),
            capture_output=True, text=True, timeout=600,
        )
        return proc.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Rust compiler error meta-tool.")
    parser.add_argument("target", help="Directory with Cargo.toml")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/cargo_check_report.json")
    parser.add_argument("--fixes-md", default=".meta_tools/reports/CARGO_CHECK_FIXES.md")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target.parent if target.is_file() else target)

    lock_path = (target.parent if target.is_file() else target) / ".meta_tools" / "cargo_check.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)

            for f in report.findings:
                tag = " [REVIEW]" if f.review_required else ""
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}{tag}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            # Write fixes md
            errors = [f for f in report.findings if f.pattern.startswith("rustc_")]
            md_path = Path(args.fixes_md)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            lines = ["# Rust Compiler Fixes Needed", ""]
            for e in errors:
                lines.append(f"## {e.pattern}: {e.file}:{e.line}")
                lines.append(f"- {e.message}")
                lines.append(f"- {e.suggestion}")
                lines.append("")
            md_path.write_text("\n".join(lines) + "\n")
            print(f"   📄 {md_path}")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
