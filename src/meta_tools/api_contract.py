#!/usr/bin/env python3
"""api_contract.py -- API change detection + migration guides.

Extracts public function signatures from Python (AST) and Rust (structural),
compares against a contracts/ baseline, flags breaking changes, and
auto-generates migration guides.

Output: contract_changes.json + MIGRATION_GUIDE.md + contracts/ baseline files
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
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


@dataclass
class Signature:
    """One public function signature."""
    name: str
    params: list[str]
    return_type: Optional[str]
    file: str
    line: int


def _fingerprint(file: str, name: str) -> str:
    raw = f"{file}:{name}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _extract_python_signatures(path: Path) -> list[Signature]:
    """Extract public function signatures from a Python file."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []

    sigs = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            params = []
            for arg in node.args.args:
                p = arg.arg
                if arg.annotation:
                    p += f": {ast.unparse(arg.annotation)}"
                params.append(p)
            ret = None
            if node.returns:
                ret = ast.unparse(node.returns)
            sigs.append(Signature(
                name=node.name, params=params, return_type=ret,
                file=str(path), line=node.lineno,
            ))
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                    params = [f"self.{a.arg}" for a in item.args.args]
                    ret = None
                    if item.returns:
                        ret = ast.unparse(item.returns)
                    sigs.append(Signature(
                        name=f"{node.name}.{item.name}", params=params,
                        return_type=ret, file=str(path), line=item.lineno,
                    ))
    return sigs


def _extract_rust_signatures(path: Path) -> list[Signature]:
    """Extract public function signatures from a Rust file."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    sigs = []
    for m in re.finditer(
        r"pub\s+(?:async\s+)?fn\s+(\w+)\s*\(([^)]*)\)\s*(?:->\s*([^\{]+))?",
        text,
    ):
        name = m.group(1)
        args_str = m.group(2).strip()
        ret = m.group(3).strip() if m.group(3) else None
        params = []
        if args_str:
            for arg in args_str.split(","):
                arg = arg.strip()
                if arg:
                    pname = arg.split(":")[-1].strip()
                    params.append(pname)
        sigs.append(Signature(
            name=name, params=params, return_type=ret,
            file=str(path), line=text[:m.start()].count("\n") + 1,
        ))
    return sigs


def _load_baseline(contracts_dir: Path) -> dict[str, Signature]:
    """Load the contracts baseline from JSON files."""
    baseline = {}
    if not contracts_dir.exists():
        return baseline
    for cf in contracts_dir.glob("*.json"):
        try:
            data = json.loads(cf.read_text(encoding="utf-8"))
            for name, sig in data.get("signatures", {}).items():
                baseline[name] = Signature(
                    name=sig["name"], params=sig["params"],
                    return_type=sig.get("return_type"),
                    file=sig.get("file", ""), line=sig.get("line", 0),
                )
        except Exception:
            continue
    return baseline


def _save_baseline(contracts_dir: Path, signatures: list[Signature]) -> None:
    """Save signatures as the contracts baseline."""
    contracts_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "signatures": {
            s.name: {
                "name": s.name, "params": s.params,
                "return_type": s.return_type,
                "file": s.file, "line": s.line,
            }
            for s in signatures
        }
    }
    atomic_write(contracts_dir / "baseline.json", json.dumps(data, indent=2))


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Scan for API contract changes vs baseline."""
    tool = "api_contract"
    report = Report(tool=tool, target=str(target))

    contracts_dir = target / "contracts"
    baseline = _load_baseline(contracts_dir)

    all_sigs: list[Signature] = []
    if target.is_file():
        files = [target] if target.suffix in (".py", ".rs") else []
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist",
                                         "contracts")]
            for name in filenames:
                if name.endswith((".py", ".rs")):
                    files.append(Path(dirpath) / name)

    for fpath in files:
        if fpath.suffix == ".py":
            all_sigs.extend(_extract_python_signatures(fpath))
        elif fpath.suffix == ".rs":
            all_sigs.extend(_extract_rust_signatures(fpath))

    # Compare against baseline
    current = {s.name: s for s in all_sigs}
    for name, old_sig in baseline.items():
        if name not in current:
            fp = _fingerprint(old_sig.file, f"removed:{name}")
            report.findings.append(Finding(
                file=old_sig.file, line=old_sig.line, column=1, tool=tool,
                pattern="api_removed", severity="critical",
                message=f"public API removed: {name}",
                suggestion="add migration guide or restore the API",
                fixable=False, confidence=0.95, fingerprint=fp,
                review_required=True,
            ))
        else:
            new_sig = current[name]
            if new_sig.params != old_sig.params:
                fp = _fingerprint(new_sig.file, f"params_changed:{name}")
                report.findings.append(Finding(
                    file=new_sig.file, line=new_sig.line, column=1, tool=tool,
                    pattern="api_params_changed", severity="high",
                    message=f"parameters changed for {name}",
                    suggestion="create MIGRATION.md with before/after",
                    fixable=False, confidence=0.9, fingerprint=fp,
                    review_required=True,
                ))
            if new_sig.return_type != old_sig.return_type:
                fp = _fingerprint(new_sig.file, f"return_changed:{name}")
                report.findings.append(Finding(
                    file=new_sig.file, line=new_sig.line, column=1, tool=tool,
                    pattern="api_return_changed", severity="high",
                    message=f"return type changed for {name}",
                    suggestion="create MIGRATION.md with before/after",
                    fixable=False, confidence=0.9, fingerprint=fp,
                    review_required=True,
                ))

    # New APIs (info only)
    for name, new_sig in current.items():
        if name not in baseline:
            fp = _fingerprint(new_sig.file, f"new_api:{name}")
            report.findings.append(Finding(
                file=new_sig.file, line=new_sig.line, column=1, tool=tool,
                pattern="api_new", severity="info",
                message=f"new public API: {name}",
                suggestion="add to contracts baseline",
                fixable=False, confidence=1.0, fingerprint=fp,
            ))

    report.scanned_files = len(files)
    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[object] = None,
        audit: Optional[object] = None) -> dict:
    """Generate migration guide for breaking changes."""
    if config is None:
        config = load_config()
    if policy is None:
        policy = load_policy()

    breaking = [f for f in report.findings if f.pattern in
                ("api_removed", "api_params_changed", "api_return_changed")]

    guide_path = Path("MIGRATION_GUIDE.md")
    lines = ["# API Migration Guide", ""]
    for f in breaking:
        lines.append(f"## {f.pattern}: {f.file}:{f.line}")
        lines.append(f"- {f.message}")
        lines.append(f"- {f.suggestion}")
        lines.append("")

    if apply:
        guide_path.parent.mkdir(parents=True, exist_ok=True)
        guide_path.write_text("\n".join(lines) + "\n")

    return {"applied": len(breaking), "skipped": 0,
            "applied_changes": [], "run_id": None}


def verify(target: Path) -> bool:
    return True


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="API contract guardian.")
    parser.add_argument("target", help="Directory to scan")
    parser.add_argument("--snapshot", action="store_true",
                        help="save current signatures as baseline")
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would be done without changes")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/contract_changes.json")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target)

    lock_path = target / ".meta_tools" / "api_contract.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)
            for f in report.findings:
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            if args.snapshot:
                all_sigs = []
                if target.is_file():
                    files = [target] if target.suffix in (".py", ".rs") else []
                else:
                    files = []
                    for dirpath, dirnames, filenames in os.walk(target):
                        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                                       and d not in (".meta_tools", "target",
                                                     "node_modules", ".venv",
                                                     "venv", "__pycache__",
                                                     "build", "dist", "contracts")]
                        for name in filenames:
                            if name.endswith((".py", ".rs")):
                                files.append(Path(dirpath) / name)
                for fpath in files:
                    if fpath.suffix == ".py":
                        all_sigs.extend(_extract_python_signatures(fpath))
                    elif fpath.suffix == ".rs":
                        all_sigs.extend(_extract_rust_signatures(fpath))
                contracts_dir = target / "contracts"
                _save_baseline(contracts_dir, all_sigs)
                print(f"   📄 {contracts_dir / 'baseline.json'} (baseline saved)")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
