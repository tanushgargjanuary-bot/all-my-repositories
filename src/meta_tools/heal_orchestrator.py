#!/usr/bin/env python3
"""heal_orchestrator.py -- Advanced scan → fix → verify loop with dashboards.

Runs multiple healing cycles. Each cycle:
  1. Scan with bug_scanner
  2. Apply fixes with bug_fixer
  3. Re-scan to confirm
  4. Optionally run cargo build / cargo test to verify

Safety:
  - Stops if a cycle makes no progress
  - Stops if build/test breaks
  - Keeps .bak backups for rollback
  - Writes a JSON report after every cycle
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .bug_scanner import scan_path, BugReport
from .bug_fixer import apply_fixes, FixResult, rollback


@dataclass
class CycleResult:
    cycle: int
    findings_before: int
    findings_after: int
    fixes_applied: int
    remaining: int
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None
    progressed: bool = False

    @property
    def resolved(self) -> bool:
        return self.remaining == 0


@dataclass
class HealReport:
    target: str
    cycles: list[CycleResult] = field(default_factory=list)
    total_fixes: int = 0
    final_findings: int = 0
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None
    rolled_back: bool = False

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
                    "progressed": c.progressed,
                    "resolved": c.resolved,
                }
                for c in self.cycles
            ],
            "total_fixes": self.total_fixes,
            "final_findings": self.final_findings,
            "build_ok": self.build_ok,
            "test_ok": self.test_ok,
            "rolled_back": self.rolled_back,
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def run_command(cmd: list[str], cwd: Path | None = None,
                timeout: int = 300) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "timed out"
    except FileNotFoundError:
        return -1, "", f"not found: {cmd[0]}"


def verify_build(workspace: Path) -> bool:
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml, skipping build")
        return True
    code, _, err = run_command(["cargo", "build", "--workspace"], cwd=workspace)
    if code == 0:
        print("    ✅ cargo build OK")
        return True
    print(f"    ❌ cargo build failed (exit {code})")
    for line in err.strip().splitlines()[-5:]:
        print(f"       {line[:200]}")
    return False


def verify_tests(workspace: Path, package: Optional[str] = None) -> bool:
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml, skipping tests")
        return True
    cmd = ["cargo", "test"]
    if package:
        cmd += ["-p", package]
    code, out, _ = run_command(cmd, cwd=workspace)
    if code == 0:
        print("    ✅ cargo test OK")
        return True
    print(f"    ❌ cargo test failed (exit {code})")
    for line in out.strip().splitlines()[-5:]:
        print(f"       {line[:200]}")
    return False


# ---------------------------------------------------------------------------
# One heal cycle
# ---------------------------------------------------------------------------

def run_cycle(target: Path, cycle_num: int, apply: bool, verify_build: bool,
              verify_test: bool, package: Optional[str],
              backup: bool) -> CycleResult:
    print(f"\n=== Cycle {cycle_num} ===")

    print("🔍 Scanning ...")
    report = scan_path(target)
    before = len(report.findings)
    summary = report.to_dict()["summary"]
    print(f"    {summary['critical']} critical, {summary['high']} high, "
          f"{summary['medium']} medium, {summary['low']} low, "
          f"{summary['fixable']} fixable")

    if before == 0:
        print("    ✅ Clean — nothing to fix")
        return CycleResult(cycle=cycle_num, findings_before=0, findings_after=0,
                           fixes_applied=0, remaining=0)

    report.write(Path(f"/tmp/heal_cycle_{cycle_num}.json"))

    fixes_applied = 0
    if apply and summary["fixable"] > 0:
        print("🔧 Fixing ...")
        result = apply_fixes(Path(f"/tmp/heal_cycle_{cycle_num}.json"),
                             apply=True, backup=backup)
        fixes_applied = result.applied
        print(f"    {result.applied} applied, {result.failed} failed, "
              f"{result.remaining} remain")

    print("🔍 Re-scanning ...")
    report_after = scan_path(target)
    after = len(report_after.findings)

    build_ok = test_ok = None
    if verify_build:
        build_ok = verify_build(target)
    if verify_test:
        test_ok = verify_tests(target, package)

    return CycleResult(cycle=cycle_num, findings_before=before, findings_after=after,
                       fixes_applied=fixes_applied, remaining=after,
                       build_ok=build_ok, test_ok=test_ok,
                       progressed=after < before)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Self-healing: scan → fix → verify cycles.")
    parser.add_argument("target", help="Directory to scan and fix")
    parser.add_argument("--cycles", "-n", type=int, default=5)
    parser.add_argument("--no-fix", action="store_true", help="scan only")
    parser.add_argument("--verify-build", action="store_true")
    parser.add_argument("--verify-test", action="store_true")
    parser.add_argument("--package", help="crate name for cargo test")
    parser.add_argument("--no-backup", action="store_true", help="skip .bak backups")
    parser.add_argument("--report", "-o", default="/tmp/heal_report.json")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 1

    heal = HealReport(target=str(target))

    for cycle in range(1, args.cycles + 1):
        c = run_cycle(target, cycle, apply=not args.no_fix,
                      verify_build=args.verify_build,
                      verify_test=args.verify_test,
                      package=args.package,
                      backup=not args.no_backup)
        heal.cycles.append(c)
        heal.total_fixes += c.fixes_applied
        heal.build_ok = c.build_ok
        heal.test_ok = c.test_ok

        if c.resolved:
            print(f"\n✅ All fixed after cycle {cycle}")
            break

        if cycle < args.cycles and not c.progressed and c.findings_after > 0:
            print(f"\n➖ No progress in cycle {cycle} — stopping (manual review needed)")
            break

        if (verify_build or verify_test) and (c.build_ok is False or c.test_ok is False):
            print("\n❌ Build/test broke — rolling back last cycle's changes")
            # rollback files touched in this cycle
            rollback([str(f) for f in Path().glob("*.bak")])
            heal.rolled_back = True
            break

    heal.final_findings = heal.cycles[-1].findings_after if heal.cycles else 0
    heal.write(args.report)

    print(f"\n📄 {args.report}")
    print(f"   Total fixes: {heal.total_fixes}")
    print(f"   Remaining: {heal.final_findings}")
    if heal.final_findings > 0:
        print(f"   ⚠️  {heal.final_findings} need manual review")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
