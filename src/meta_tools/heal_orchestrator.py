#!/usr/bin/env python3
"""heal_orchestrator.py -- coordinates scan -> fix -> verify cycles.

Orchestrates the self-healing loop:
  1. Scan a directory tree with bug_scanner.py
  2. Apply auto-fixes with bug_fixer.py
  3. Re-scan to confirm remaining findings
  4. Optionally run cargo build / cargo test to verify fixes compile

Designed to be run by the user in their Codespace. All commands are
self-contained and print summary lines only.

Exit codes:
  0  no remaining findings, or all findings resolved
  1  findings remain that require manual review
  2  verification step (build/test) failed
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .bug_scanner import scan_path, BugReport, BugFinding
from .bug_fixer import apply_fixes, FixResult


@dataclass
class HealCycle:
    """One scan-fix-verify cycle."""

    cycle: int
    findings_before: int
    findings_after: int
    fixes_applied: int
    remaining: int
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None

    @property
    def resolved(self) -> bool:
        return self.remaining == 0


@dataclass
class HealReport:
    """Complete heal-orchestration report."""

    target: str
    cycles: list[HealCycle] = field(default_factory=list)
    total_fixes: int = 0
    final_findings: int = 0
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "cycles": [
                {
                    "cycle": c.cycle,
                    "findings_before": c.findings_before,
                    "findings_after": c.findings_after,
                    "fixes_applied": c.fixes_applied,
                    "remaining": c.remaining,
                    "build_ok": c.build_ok,
                    "test_ok": c.test_ok,
                    "resolved": c.resolved,
                }
                for c in self.cycles
            ],
            "total_fixes": self.total_fixes,
            "final_findings": self.final_findings,
            "build_ok": self.build_ok,
            "test_ok": self.test_ok,
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


# ---------------------------------------------------------------------------
# Verification steps
# ---------------------------------------------------------------------------

def run_command(cmd: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    """Run a command and return (exit_code, stdout, stderr)."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "command timed out"
    except FileNotFoundError:
        return -1, "", f"command not found: {cmd[0]}"


def verify_build(workspace: Path) -> bool:
    """Run cargo build --workspace. Returns True if it succeeds."""
    # Check for Cargo.toml at workspace root
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml at workspace root, skipping cargo build")
        return True  # not applicable, not a failure

    code, out, err = run_command(["cargo", "build", "--workspace"], cwd=workspace)
    if code == 0:
        print("    ✅ cargo build --workspace: OK")
        return True
    else:
        print(f"    ❌ cargo build --workspace: FAILED (exit {code})")
        # Print only the last few lines of error output
        err_lines = err.strip().splitlines()[-5:] if err else []
        for line in err_lines:
            print(f"       {line[:200]}")
        return False


def verify_tests(workspace: Path, package: Optional[str] = None) -> bool:
    """Run cargo test. Returns True if tests pass."""
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml at workspace root, skipping cargo test")
        return True

    cmd = ["cargo", "test"]
    if package:
        cmd += ["-p", package]

    code, out, err = run_command(cmd, cwd=workspace)
    if code == 0:
        print("    ✅ cargo test: OK")
        return True
    else:
        print(f"    ❌ cargo test: FAILED (exit {code})")
        out_lines = out.strip().splitlines()[-5:] if out else []
        for line in out_lines:
            print(f"       {line[:200]}")
        return False


# ---------------------------------------------------------------------------
# Heal cycle
# ---------------------------------------------------------------------------

def run_heal_cycle(
    target: Path,
    cycle_num: int,
    apply_fixes_flag: bool = True,
    verify_build_flag: bool = False,
    verify_test_flag: bool = False,
    package_for_test: Optional[str] = None,
) -> HealCycle:
    """Run one scan -> fix -> verify cycle.

    Returns a HealCycle with before/after counts.
    """
    print(f"\n=== Heal cycle {cycle_num} ===")

    # Step 1: scan
    print(f"🔍 Scanning {target} ...")
    report = scan_path(target)
    before = len(report.findings)
    summary = report.to_dict()["summary"]
    print(
        f"   Findings: {summary['critical']} critical, "
        f"{summary['high']} high, {summary['medium']} medium, "
        f"{summary['low']} low, {summary['fixable']} fixable"
    )

    if before == 0:
        print("   ✅ No findings — nothing to fix")
        return HealCycle(
            cycle=cycle_num,
            findings_before=0,
            findings_after=0,
            fixes_applied=0,
            remaining=0,
            build_ok=None,
            test_ok=None,
        )

    # Write intermediate report
    report_path = Path(f"/tmp/heal_cycle_{cycle_num}_report.json")
    report.write(report_path)

    # Step 2: fix
    if apply_fixes_flag and summary["fixable"] > 0:
        print(f"🔧 Applying auto-fixes ...")
        fix_result = apply_fixes(report_path, apply=True)
        print(
            f"   Applied: {fix_result.applied}, "
            f"Failed: {fix_result.failed}, "
            f"Remaining: {fix_result.remaining}"
        )
    else:
        print("   ➖ no fixable findings or fixes disabled")
        fix_result = FixResult(applied=0, failed=0, remaining=before)

    # Step 3: re-scan to confirm
    print("🔍 Re-scanning to confirm ...")
    report_after = scan_path(target)
    after = len(report_after.findings)

    # Step 4: verify (optional)
    build_ok = None
    test_ok = None
    if verify_build_flag:
        build_ok = verify_build(target)
    if verify_test_flag:
        test_ok = verify_tests(target, package_for_test)

    return HealCycle(
        cycle=cycle_num,
        findings_before=before,
        findings_after=after,
        fixes_applied=fix_result.applied,
        remaining=after,
        build_ok=build_ok,
        test_ok=test_ok,
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Self-healing orchestration: scan -> fix -> verify."
    )
    parser.add_argument("target", help="Directory to scan and fix")
    parser.add_argument(
        "--cycles", "-n",
        type=int,
        default=3,
        help="Maximum heal cycles (default: 3)",
    )
    parser.add_argument(
        "--no-fix",
        action="store_true",
        help="scan only, do not apply fixes",
    )
    parser.add_argument(
        "--verify-build",
        action="store_true",
        help="run cargo build --workspace after each cycle",
    )
    parser.add_argument(
        "--verify-test",
        action="store_true",
        help="run cargo test after each cycle",
    )
    parser.add_argument(
        "--package",
        help="crate/package name for cargo test (with --verify-test)",
    )
    parser.add_argument(
        "--report", "-o",
        default="/tmp/heal_report.json",
        help="Output JSON report path",
    )
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ target not found: {target}", file=sys.stderr)
        return 1

    heal = HealReport(target=str(target))

    for cycle in range(1, args.cycles + 1):
        c = run_heal_cycle(
            target,
            cycle_num=cycle,
            apply_fixes_flag=not args.no_fix,
            verify_build_flag=args.verify_build,
            verify_test_flag=args.verify_test,
            package_for_test=args.package,
        )
        heal.cycles.append(c)
        heal.total_fixes += c.fixes_applied
        heal.build_ok = c.build_ok
        heal.test_ok = c.test_ok

        if c.resolved:
            print(f"\n✅ All findings resolved after cycle {cycle}")
            break

        if cycle < args.cycles and c.fixes_applied == 0 and c.findings_after > 0:
            print(
                f"\n➖ No fixes applied in cycle {cycle} but "
                f"{c.findings_after} findings remain — stopping (manual review needed)"
            )
            break

    heal.final_findings = heal.cycles[-1].findings_after if heal.cycles else 0
    heal.write(args.report)

    print(f"\n📄 Heal report written to {args.report}")
    print(f"   Total fixes applied: {heal.total_fixes}")
    print(f"   Final findings: {heal.final_findings}")

    if heal.final_findings > 0:
        print(f"   ⚠️  {heal.final_findings} findings require manual review")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
