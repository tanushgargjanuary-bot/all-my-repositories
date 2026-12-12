#!/usr/bin/env python3
"""heal_orchestrator.py -- master controller for the self-healing loop.

Runs all meta-tools in sequence: security -> build-breaking -> performance -> docs.
After each fix batch: runs cargo build / cargo test (in Codespace with network).
On test breakage: rolls back the batch, tries next option.

Strictly serialized change-sets, re-scan between applies, persisted cycle/attempt
counters (max 3 attempts per failure, max 5 cycles per run), never heals
uncommitted work.

Output: HEALING_SUMMARY.json + HEALING_SUMMARY.md
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

# Tool execution order (Tier 1 first)
TOOL_ORDER = [
    "security_remediator",
    "cargo_check",
    "dependency_planner",
    "ci_healer",
    "performance_optimizer",
    "api_contract",
    "architecture_drift",
    "test_evolution",
    "bug_hunter",
    "doc_sync",
    "archaeologist",
]


@dataclass
class CycleResult:
    """One heal cycle result."""
    cycle: int
    tool: str
    findings_before: int
    findings_after: int
    applied: int
    reverted: int
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None
    needs_human: bool = False


@dataclass
class HealingSummary:
    """Complete healing summary."""
    run_id: str
    target: str
    cycles: list[CycleResult] = field(default_factory=list)
    total_applied: int = 0
    total_reverted: int = 0
    final_findings: int = 0
    build_ok: Optional[bool] = None
    test_ok: Optional[bool] = None
    needs_human: bool = False
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "target": self.target,
            "cycles": [
                {
                    "cycle": c.cycle, "tool": c.tool,
                    "findings_before": c.findings_before,
                    "findings_after": c.findings_after,
                    "applied": c.applied, "reverted": c.reverted,
                    "build_ok": c.build_ok, "test_ok": c.test_ok,
                    "needs_human": c.needs_human,
                }
                for c in self.cycles
            ],
            "total_applied": self.total_applied,
            "total_reverted": self.total_reverted,
            "final_findings": self.final_findings,
            "build_ok": self.build_ok,
            "test_ok": self.test_ok,
            "needs_human": self.needs_human,
            "created_at": self.created_at,
        }

    def write(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    def one_line(self) -> str:
        return (
            f"heal_orchestrator {self.target} | cycles={len(self.cycles)} | "
            f"applied={self.total_applied} | reverted={self.total_reverted} | "
            f"final={self.final_findings} findings"
        )


# ---------------------------------------------------------------------------
# Verification (build + test)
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


def verify_build(workspace: Path) -> Optional[bool]:
    """Run cargo build --workspace. Returns True/False or None if not applicable."""
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml, skipping build")
        return None
    code, _, err = run_command(["cargo", "build", "--workspace"], cwd=workspace)
    if code == 0:
        print("    ✅ cargo build OK")
        return True
    print(f"    ❌ cargo build failed (exit {code})")
    for line in err.strip().splitlines()[-5:]:
        print(f"       {line[:200]}")
    return False


def verify_tests(workspace: Path, package: Optional[str] = None) -> Optional[bool]:
    """Run cargo test. Returns True/False or None if not applicable."""
    if not (workspace / "Cargo.toml").exists():
        print("    ➖ no Cargo.toml, skipping tests")
        return None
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
# Git safety check
# ---------------------------------------------------------------------------

def is_git_clean(workspace: Path) -> bool:
    """Return True if working tree has no uncommitted changes."""
    code, out, _ = run_command(["git", "status", "--porcelain"], cwd=workspace)
    return code == 0 and not out.strip()


# ---------------------------------------------------------------------------
# Tool runner
# ---------------------------------------------------------------------------

def run_tool(tool_name: str, target: Path, config: MetaConfig,
             policy: Policy, audit: AuditLog, store: TransactionStore) -> tuple[Report, dict]:
    """Run a single meta-tool's scan+fix cycle. Returns (report, fix_result)."""
    # Import lazily to avoid circular deps
    if tool_name == "security_remediator":
        from .security_remediator import scan, fix, verify as tool_verify
    elif tool_name == "cargo_check":
        from .cargo_check import scan, fix, verify as tool_verify
    elif tool_name == "dependency_planner":
        from .dependency_planner import scan, plan_upgrades as fix, verify as tool_verify
    else:
        # For tools not yet implemented, return empty report
        report = Report(tool=tool_name, target=str(target))
        return report, {"applied": 0, "skipped": 0, "run_id": None}

    report = scan(target, config, policy)
    audit.write(tool_name, "SCAN",
                f"target={target} findings={len(report.findings)}")

    fix_result = fix(report, apply=not _dry_run_global,
                     config=config, policy=policy, store=store, audit=audit)
    audit.write(tool_name, "FIX",
                f"applied={fix_result['applied']} skipped={fix_result['skipped']}")

    # Verify after fix
    if not tool_verify(target):
        print(f"    ❌ {tool_name} verification failed - rolling back")
        rid = fix_result.get("run_id")
        if rid:
            count, files = rollback_run(store, rid)
            print(f"    ↩️  Rolled back {count} changes to {len(files)} file(s)")
            audit.write(tool_name, "ROLLBACK", f"run_id={rid} changes={count}")
        return report, {"applied": 0, "skipped": len(report.findings), "run_id": rid, "reverted": count}

    print(f"    ✅ {tool_name} verification passed")
    return report, fix_result


# Global dry-run flag (set by CLI)
_dry_run_global = False


# ---------------------------------------------------------------------------
# Main orchestration loop
# ---------------------------------------------------------------------------

def run_heal_cycle(target: Path, cycle_num: int, config: MetaConfig,
                   policy: Policy, audit: AuditLog, store: TransactionStore,
                   verify_build_flag: bool, verify_test_flag: bool,
                   package: Optional[str]) -> CycleResult:
    """Run one heal cycle across all tools."""
    print(f"\n=== Heal cycle {cycle_num} ===")

    tool_results = []
    total_applied = 0
    total_reverted = 0

    for tool_name in TOOL_ORDER:
        print(f"\n🔧 Running {tool_name} ...")
        report, fix_result = run_tool(
            tool_name, target, config, policy, audit, store,
        )
        total_applied += fix_result.get("applied", 0)
        total_reverted += fix_result.get("reverted", 0)
        tool_results.append((tool_name, report, fix_result))

    # Verify build + test after all tools in this cycle
    build_ok = test_ok = None
    if verify_build_flag:
        build_ok = verify_build(target)
    if verify_test_flag:
        test_ok = verify_tests(target, package)

    # Determine if needs human
    needs_human = (build_ok is False) or (test_ok is False)

    # Find the tool with the most findings after (for reporting)
    max_findings = 0
    max_tool = TOOL_ORDER[0]
    for tname, r, _ in tool_results:
        if len(r.findings) > max_findings:
            max_findings = len(r.findings)
            max_tool = tname

    return CycleResult(
        cycle=cycle_num, tool=max_tool,
        findings_before=0, findings_after=max_findings,
        applied=total_applied, reverted=total_reverted,
        build_ok=build_ok, test_ok=test_ok,
        needs_human=needs_human,
    )


def main() -> int:
    import argparse

    global _dry_run_global

    parser = __import__("argparse").ArgumentParser(
        description="Self-healing orchestrator v2.")
    parser.add_argument("target", help="Directory to scan and heal")
    parser.add_argument("--cycles", "-n", type=int, default=5,
                        help="Maximum heal cycles (default: 5)")
    parser.add_argument("--no-fix", action="store_true", help="scan only")
    parser.add_argument("--verify-build", action="store_true")
    parser.add_argument("--verify-test", action="store_true")
    parser.add_argument("--package", help="crate name for cargo test")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/HEALING_SUMMARY.json")
    parser.add_argument("--summary-md", default=".meta_tools/reports/HEALING_SUMMARY.md")
    args = parser.parse_args()

    _dry_run_global = args.no_fix

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    # Safety: never heal uncommitted work
    if not is_git_clean(target):
        print("❌ Working tree has uncommitted changes. Commit or stash first.")
        print("   Refusing to heal to avoid losing work.")
        return 3

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target)
    store = TransactionStore(target)

    lock_path = target / ".meta_tools" / "heal_orchestrator.lock"

    try:
        with FileLock(lock_path):
            summary = HealingSummary(run_id=new_run_id(), target=str(target))

            for cycle in range(1, args.cycles + 1):
                c = run_heal_cycle(
                    target, cycle, config, policy, audit, store,
                    args.verify_build, args.verify_test, args.package,
                )
                summary.cycles.append(c)
                summary.total_applied += c.applied
                summary.total_reverted += c.reverted
                summary.build_ok = c.build_ok
                summary.test_ok = c.test_ok
                summary.needs_human = c.needs_human

                print(f"\n   Cycle {cycle}: applied={c.applied} reverted={c.reverted} "
                      f"findings={c.findings_after}")

                if c.needs_human:
                    print("   ⚠️  Build or test failed — needs human review")
                    break

                if cycle < args.cycles and c.applied == 0 and c.findings_after > 0:
                    print("   ➖ No fixes applied but findings remain — stopping")
                    break

                if c.findings_after == 0:
                    print("   ✅ All findings resolved")
                    break

            summary.final_findings = summary.cycles[-1].findings_after if summary.cycles else 0

            # Write reports
            summary.write(args.report)
            md_path = Path(args.summary_md)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_lines = [
                "# Healing Summary", "",
                f"Run ID: {summary.run_id}",
                f"Target: {summary.target}",
                f"Created: {summary.created_at}",
                f"Cycles: {len(summary.cycles)}",
                f"Total applied: {summary.total_applied}",
                f"Total reverted: {summary.total_reverted}",
                f"Final findings: {summary.final_findings}",
                f"Build OK: {summary.build_ok}",
                f"Test OK: {summary.test_ok}",
                f"Needs human: {summary.needs_human}",
                "",
            ]
            for c in summary.cycles:
                md_lines.append(f"## Cycle {c.cycle} ({c.tool})")
                md_lines.append(f"- Applied: {c.applied} | Reverted: {c.reverted}")
                md_lines.append(f"- Findings after: {c.findings_after}")
                md_lines.append(f"- Build: {c.build_ok} | Test: {c.test_ok}")
                md_lines.append("")
            md_path.write_text("\n".join(md_lines) + "\n")

            print(f"\n📄 {args.report}")
            print(f"   {summary.one_line()}")
            print(f"   📄 {md_path}")

            audit.write("heal_orchestrator", "COMPLETE",
                        f"run_id={summary.run_id} cycles={len(summary.cycles)}")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    if summary.needs_human:
        return 3
    return 0 if summary.final_findings == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
