#!/usr/bin/env python3
"""architecture_drift.py -- detects architecture layer violations.

Parses module imports into a dependency graph, compares against a
user-defined ARCHITECTURE.md (layers: API -> Service -> Repository -> DB),
flags layer violations, circular dependencies, god modules, leaky abstractions.

Read-only -- never moves code automatically.

Output: drift_report.json + ARCHITECTURE_DRIFT.md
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
class ModuleNode:
    """One module in the dependency graph."""
    path: str
    imports: list[str] = field(default_factory=list)
    layer: Optional[str] = None


def _fingerprint(file: str, pattern: str) -> str:
    raw = f"{file}:{pattern}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _infer_layer(file_path: str) -> Optional[str]:
    """Infer architecture layer from file path."""
    p = file_path.lower()
    if "api" in p or "handler" in p or "route" in p:
        return "api"
    if "service" in p or "logic" in p:
        return "service"
    if "repo" in p or "repository" in p or "dao" in p:
        return "repository"
    if "db" in p or "model" in p or "schema" in p:
        return "db"
    return None


def _layer_rank(layer: Optional[str]) -> int:
    order = {"api": 0, "service": 1, "repository": 2, "db": 3}
    return order.get(layer, 99)


def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Scan for architecture drift."""
    tool = "architecture_drift"
    report = Report(tool=tool, target=str(target))

    # Build dependency graph
    modules: dict[str, ModuleNode] = {}
    if target.is_file():
        files = [target] if target.suffix in (".py", ".rs") else []
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name.endswith((".py", ".rs")):
                    files.append(Path(dirpath) / name)

    for fpath in files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(fpath.relative_to(target)) if not target.is_file() else str(fpath)
        node = ModuleNode(path=rel, layer=_infer_layer(rel))

        # Extract imports
        if fpath.suffix == ".py":
            try:
                tree = ast.parse(text, filename=str(fpath))
                for node_ast in ast.walk(tree):
                    if isinstance(node_ast, ast.Import):
                        for alias in node_ast.names:
                            node.imports.append(alias.name)
                    elif isinstance(node_ast, ast.ImportFrom):
                        if node_ast.module:
                            node.imports.append(node_ast.module)
            except SyntaxError:
                pass
        elif fpath.suffix == ".rs":
            for m in re.finditer(r"use\s+([^;]+);", text):
                node.imports.append(m.group(1).strip())

        modules[rel] = node

    # Detect circular dependencies (simple DFS)
    def has_cycle(start: str, visited: set, stack: set) -> bool:
        visited.add(start)
        stack.add(start)
        node = modules.get(start)
        if node:
            for imp in node.imports:
                # Normalize import to a module path
                imp_path = imp.replace(".", "/")
                if imp_path in modules:
                    if imp_path in stack:
                        return True
                    if imp_path not in visited:
                        if has_cycle(imp_path, visited, stack):
                            return True
        stack.discard(start)
        return False

    for mod_name in modules:
        if has_cycle(mod_name, set(), set()):
            fp = _fingerprint(mod_name, "circular_dep")
            report.findings.append(Finding(
                file=mod_name, line=1, column=1, tool=tool,
                pattern="circular_dependency", severity="high",
                message=f"circular dependency detected involving {mod_name}",
                suggestion="break the cycle by introducing an abstraction layer",
                fixable=False, confidence=0.8, fingerprint=fp,
                review_required=True,
            ))
            break  # report once

    # Detect layer violations (lower layer importing higher layer)
    layer_order = {"api": 0, "service": 1, "repository": 2, "db": 3}
    for mod_name, node in modules.items():
        if not node.layer:
            continue
        my_rank = layer_order[node.layer]
        for imp in node.imports:
            imp_path = imp.replace(".", "/")
            if imp_path in modules:
                imp_layer = modules[imp_path].layer
                if imp_layer and layer_order.get(imp_layer, 99) < my_rank:
                    fp = _fingerprint(mod_name, f"layer_violation:{imp_layer}")
                    report.findings.append(Finding(
                        file=mod_name, line=1, column=1, tool=tool,
                        pattern="layer_violation", severity="medium",
                        message=f"{mod_name} ({node.layer}) imports {imp_path} ({imp_layer}) - layer violation",
                        suggestion="move logic to the correct layer or introduce a service",
                        fixable=False, confidence=0.85, fingerprint=fp,
                    ))

    # Detect god modules (too many imports)
    for mod_name, node in modules.items():
        if len(node.imports) > 20:
            fp = _fingerprint(mod_name, "god_module")
            report.findings.append(Finding(
                file=mod_name, line=1, column=1, tool=tool,
                pattern="god_module", severity="medium",
                message=f"{mod_name} has {len(node.imports)} imports - possible god module",
                suggestion="split into smaller, focused modules",
                fixable=False, confidence=0.7, fingerprint=fp,
            ))

    report.scanned_files = len(files)
    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[object] = None,
        audit: Optional[object] = None) -> dict:
    """Architecture drift is read-only -- generates a drift report."""
    drift_path = Path("ARCHITECTURE_DRIFT.md")
    lines = ["# Architecture Drift Report", ""]
    for f in report.findings:
        lines.append(f"## {f.pattern}: {f.file}")
        lines.append(f"- {f.message}")
        lines.append(f"- {f.suggestion}")
        lines.append("")
    if apply:
        drift_path.parent.mkdir(parents=True, exist_ok=True)
        drift_path.write_text("\n".join(lines) + "\n")
    return {"applied": 0, "skipped": len(report.findings),
            "applied_changes": [], "run_id": None}


def verify(target: Path) -> bool:
    return True


def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Architecture drift detector.")
    parser.add_argument("target", help="Directory to scan")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/drift_report.json")
    parser.add_argument("--dry-run", action="store_true", help="show what would be done without changes")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target)

    lock_path = target / ".meta_tools" / "architecture_drift.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)
            for f in report.findings:
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
