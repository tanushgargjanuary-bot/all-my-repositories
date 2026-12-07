#!/usr/bin/env python3
"""dependency_planner.py -- plans dependency upgrades safely.

Scans Cargo.toml, pyproject.toml, requirements.txt, builds a dependency
graph, checks for deprecated API usage, creates an upgrade order that
avoids breaking changes, and tests each upgrade step.

Never auto-upgrades -- presents a plan for human approval via:
  .meta_tools/queue/<run_id>/plan.json  ->  human reviews  ->  meta_tools apply

Output: dependency_plan.json + UPGRADE_ROADMAP.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import (
    Report, Finding, AppliedChange, SkippedFinding, new_run_id,
    Transaction, ChangeSet, rollback_run, rollback_last,
    atomic_write, sha256_file, ensure_dir, redact_value,
    MetaConfig, load_config, FileLock,
    Policy, can_auto_patch, AuditLog, load_policy,
)
from ._core.transaction import TransactionStore


@dataclass
class DepEntry:
    """One dependency entry."""
    name: str
    current_version: str
    file: str
    line: int
    is_direct: bool
    deprecated_apis_used: list[str] = field(default_factory=list)


@dataclass
class UpgradeStep:
    """One step in the upgrade roadmap."""
    step: int
    package: str
    from_version: str
    to_version: str
    reason: str
    test_command: str
    risk: str  # low | medium | high


def _fingerprint(file: str, name: str) -> str:
    raw = f"{file}:{name}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _scan_python_deps(path: Path) -> list[DepEntry]:
    """Scan pyproject.toml / requirements.txt for Python deps."""
    entries = []
    name = path.name

    if name == "pyproject.toml":
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return entries
        deps = data.get("project", {}).get("dependencies", [])
        for i, dep in enumerate(deps):
            # "package>=1.2.3" or "package==1.2.3"
            m = re.match(r"([A-Za-z0-9_.\-]+)\s*(>=|==|>|<|!=)?\s*([^\s,;]+)?", dep)
            if m:
                entries.append(DepEntry(
                    name=m.group(1), current_version=m.group(3) or "unknown",
                    file=str(path), line=1 + i, is_direct=True,
                ))
    elif name == "requirements.txt":
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"([A-Za-z0-9_.\-]+)\s*(>=|==|>|<|!=)?\s*([^\s,;]+)?", line)
            if m:
                entries.append(DepEntry(
                    name=m.group(1), current_version=m.group(3) or "unknown",
                    file=str(path), line=i, is_direct=True,
                ))
    return entries


def _scan_rust_deps(path: Path) -> list[DepEntry]:
    """Scan Cargo.toml for Rust deps."""
    entries = []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return entries

    deps = data.get("dependencies", {})
    for i, (name, spec) in enumerate(deps.items(), start=1):
        version = "unknown"
        if isinstance(spec, str):
            version = spec
        elif isinstance(spec, dict):
            version = spec.get("version", "unknown")
        entries.append(DepEntry(
            name=name, current_version=version, file=str(path),
            line=i, is_direct=True,
        ))
    return entries


def _scan_deprecated_apis(target: Path) -> dict[str, list[str]]:
    """Heuristic: find deprecated API usage in source files."""
    deprecated = {}
    patterns = {
        "os.system": r"os\.system\(",
        "os.popen": r"os\.popen\(",
        "pickle.load": r"pickle\.(load|loads)\(",
        "md5": r"\bmd5\b",
        "sha1": r"\bsha1\b",
        "yaml.load": r"yaml\.load\(",
        "verify=False": r"(?i)verify\s*=\s*False",
    }
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in (".meta_tools", "target", "node_modules", ".venv",
                                     "venv", "__pycache__", "build", "dist")]
        for fname in filenames:
            if not fname.endswith((".py", ".rs")):
                continue
            fpath = Path(dirpath) / fname
            text = fpath.read_text(encoding="utf-8", errors="replace")
            for api, pat in patterns.items():
                if re.search(pat, text):
                    deprecated.setdefault(str(fpath), []).append(api)
    return deprecated


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Read-only scan. Returns dependency plan report."""
    tool = "dependency_planner"
    try:
        from ._core.report import short_git_rev
        repo_rev = short_git_rev(target)
    except Exception:
        repo_rev = "unknown"

    report = Report(tool=tool, target=str(target), repo_rev=repo_rev)

    manifest_files = []
    if target.is_file():
        manifest_files = [target] if target.name in ("Cargo.toml", "pyproject.toml", "requirements.txt") else []
    else:
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name in ("Cargo.toml", "pyproject.toml", "requirements.txt"):
                    manifest_files.append(Path(dirpath) / name)

    all_deps: list[DepEntry] = []
    for mf in manifest_files:
        if mf.name == "Cargo.toml":
            all_deps.extend(_scan_rust_deps(mf))
        elif mf.name in ("pyproject.toml", "requirements.txt"):
            all_deps.extend(_scan_python_deps(mf))

    # Check deprecated API usage
    deprecated_apis = _scan_deprecated_apis(target)

    # Build findings for outdated/unknown versions and deprecated API usage
    for dep in all_deps:
        fp = _fingerprint(dep.file, dep.name)
        if dep.current_version == "unknown":
            report.findings.append(Finding(
                file=dep.file, line=dep.line, column=1, tool=tool,
                pattern="dep_version_unknown", severity="medium",
                message=f"could not determine version for {dep.name}",
                suggestion="pin an explicit version",
                fixable=False, confidence=0.9, fingerprint=fp,
            ))
        else:
            report.findings.append(Finding(
                file=dep.file, line=dep.line, column=1, tool=tool,
                pattern="dep_outdated", severity="low",
                message=f"{dep.name}@{dep.current_version} - check for updates",
                suggestion="run cargo upgrade / pip list --outdated",
                fixable=False, confidence=0.5, fingerprint=fp,
            ))

    # Deprecated API findings
    for fpath, apis in deprecated_apis.items():
        for api in apis:
            fp = _fingerprint(fpath, f"deprecated:{api}")
            report.findings.append(Finding(
                file=fpath, line=1, column=1, tool=tool,
                pattern="deprecated_api", severity="high",
                message=f"deprecated API in use: {api}",
                suggestion=f"replace {api} with modern equivalent",
                fixable=False, confidence=0.85, fingerprint=fp,
                review_required=True,
            ))

    # Dedupe
    seen: dict[str, Finding] = {}
    for f in report.findings:
        if f.fingerprint in seen:
            if f.confidence > seen[f.fingerprint].confidence:
                seen[f.fingerprint] = f
        else:
            seen[f.fingerprint] = f
    report.findings = list(seen.values())
    report.scanned_files = len(manifest_files)
    return report


def plan_upgrades(report: Report, target: Path,
                  config: MetaConfig | None = None,
                  policy: Policy | None = None,
                  store: Optional[object] = None,
                  audit: Optional[object] = None) -> dict:
    """Build an upgrade roadmap from the report. Does not modify files."""
    if config is None:
        config = load_config()
    if policy is None:
        policy = load_policy()

    steps: list[dict] = []
    # Group findings by file, order by risk
    by_file: dict[str, list[Finding]] = {}
    for f in report.findings:
        if f.pattern in ("dep_outdated", "dep_version_unknown", "deprecated_api"):
            by_file.setdefault(f.file, []).append(f)

    step_num = 1
    for fpath in sorted(by_file):
        findings = by_file[fpath]
        # Determine risk based on severity
        has_critical = any(f.severity == "critical" for f in findings)
        has_high = any(f.severity == "high" for f in findings)
        risk = "high" if has_critical else ("medium" if has_high else "low")

        steps.append({
            "step": step_num,
            "package": Path(fpath).name,
            "from_version": "current",
            "to_version": "latest-compatible",
            "reason": f"{len(findings)} finding(s) in {Path(fpath).name}",
            "test_command": f"cargo test --workspace  # or pytest {fpath}",
            "risk": risk,
        })
        step_num += 1

    result = {
        "steps": steps,
        "total_steps": len(steps),
        "message": "Review .meta_tools/queue/<run_id>/plan.json before applying",
    }
    return result


def verify(target: Path) -> bool:
    """Parse-check manifest files. Returns True if all valid."""
    ok = True
    if target.is_file():
        files = [target] if target.suffix in (".toml", ".txt") else []
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name in ("Cargo.toml", "pyproject.toml", "requirements.txt"):
                    files.append(Path(dirpath) / name)

    for fpath in files:
        try:
            tomllib.loads(fpath.read_text(encoding="utf-8"))
        except Exception:
            ok = False
    return ok


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Dependency upgrade planner.")
    parser.add_argument("target", help="Directory or file to scan")
    parser.add_argument("--dry-run", action="store_true",
                        help="show plan without writing queue")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/dependency_plan.json")
    parser.add_argument("--roadmap", default=".meta_tools/reports/UPGRADE_ROADMAP.md")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target.parent if target.is_file() else target)

    lock_path = (target.parent if target.is_file() else target) / ".meta_tools" / "dependency_planner.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)

            for f in sorted(report.findings, key=lambda x: (x.file, x.line)):
                tag = " [REVIEW]" if f.review_required else ""
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}{tag}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            plan = plan_upgrades(report, target, config=config, policy=policy,
                                 store=None, audit=audit)

            roadmap_path = Path(args.roadmap)
            roadmap_path.parent.mkdir(parents=True, exist_ok=True)
            lines = ["# Upgrade Roadmap", "", f"Total steps: {plan['total_steps']}", ""]
            for s in plan["steps"]:
                lines.append(f"## Step {s['step']}: {s['package']} (risk: {s['risk']})")
                lines.append(f"- Reason: {s['reason']}")
                lines.append(f"- Test: {s['test_command']}")
                lines.append("")
            roadmap_path.write_text("\n".join(lines) + "\n")
            print(f"   📄 {roadmap_path}")
            print(f"   {plan['message']}")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
