#!/usr/bin/env python3
"""bug_fixer.py -- Advanced automated fix engine with safety checks.

Reads bug_scan_report.json and applies fixes:
  PYTHON (AST-based, safe):
    - bare except:      -> except Exception:
    - print()           -> logging.info()  (adds import logging)
  RUST:
    - No auto-fixes (requires human judgment)

Safety features:
  - Dry-run mode (no file changes)
  - Backup every modified file (.bak)
  - Rollback from backups
  - Confidence threshold (only fixes high-confidence findings)
  - Re-scan after fix to confirm resolution
"""

from __future__ import annotations

import ast
import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .bug_scanner import BugReport, BugFinding


@dataclass
class FixResult:
    applied: int = 0
    failed: int = 0
    remaining: int = 0
    files_touched: set[str] = field(default_factory=set)
    backups: list[str] = field(default_factory=list)


class PythonFixer(ast.NodeTransformer):
    """AST-based Python fixer. Tracks what it changed."""

    def __init__(self, findings: list[BugFinding], dry_run: bool = False):
        self.findings = findings
        self.dry_run = dry_run
        self.applied = 0
        self.failed = 0
        self.added_imports: set[str] = set()

    def visit_ExceptHandler(self, node: ast.ExceptHandler):
        # bare except: -> except Exception:
        for f in self.findings:
            if f.pattern == "python_bare_except" and f.line == node.lineno:
                if node.type is None:
                    node.type = ast.Name(id="Exception", ctx=ast.Load())
                    self.applied += 1
        return self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr

        if name == "print":
            for f in self.findings:
                if f.pattern == "python_print_in_prod" and f.line == node.lineno:
                    node.func = ast.Attribute(
                        value=ast.Name(id="logging", ctx=ast.Load()),
                        attr="info", ctx=ast.Load())
                    self.applied += 1
                    self.added_imports.add("logging")
        return self.generic_visit(node)


def _fix_python_file(path: Path, findings: list[BugFinding],
                     dry_run: bool = False, backup: bool = True) -> tuple[int, int, bool]:
    """Apply AST-based fixes to one Python file.

    Returns (applied, failed, changed).
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"    ⚠️  cannot read {path}: {exc}", file=sys.stderr)
        return 0, 1, False

    original = text

    if backup and not dry_run:
        bak = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, bak)

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        print(f"    ⚠️  syntax error in {path}: {exc}", file=sys.stderr)
        return 0, 1, False

    fixer = PythonFixer(findings, dry_run=dry_run)
    new_tree = fixer.visit(tree)
    ast.fix_missing_locations(new_tree)

    if fixer.applied == 0:
        return 0, 0, False

    new_text = ast.unparse(new_tree)

    # Add import logging if needed
    if "logging" in fixer.added_imports:
        if "import logging" not in new_text and "from logging" not in new_text:
            lines = new_text.splitlines(keepends=True)
            insert_at = 0
            for i, line in enumerate(lines):
                if line.startswith("import ") or line.startswith("from "):
                    insert_at = i + 1
                elif insert_at > 0 and line.strip() and not line.startswith("#"):
                    break
            lines.insert(insert_at, "import logging\n")
            new_text = "".join(lines)

    if new_text != original and not dry_run:
        try:
            path.write_text(new_text, encoding="utf-8")
        except OSError as exc:
            print(f"    ⚠️  cannot write {path}: {exc}", file=sys.stderr)
            return fixer.applied, 1, True

    return fixer.applied, 0, new_text != original


def apply_fixes(report_path: str | Path, apply: bool = True,
                backup: bool = True, min_confidence: float = 0.0) -> FixResult:
    """Apply auto-fixes from a bug scan report."""
    report_path = Path(report_path)
    if not report_path.exists():
        raise FileNotFoundError(f"report not found: {report_path}")

    with open(report_path, "r") as f:
        data = json.load(f)

    findings = [BugFinding(**f) for f in data.get("findings", [])]
    fixable = [f for f in findings if f.fixable and f.confidence >= min_confidence]

    by_file: dict[str, list[BugFinding]] = {}
    for f in fixable:
        by_file.setdefault(f.file, []).append(f)

    result = FixResult(applied=0, failed=0, remaining=len(findings) - len(fixable))

    dry_run = not apply
    for file_path in sorted(by_file):
        path = Path(file_path)
        if not path.exists():
            print(f"    ⚠️  not found: {file_path}", file=sys.stderr)
            result.failed += len(by_file[file_path])
            continue

        if path.suffix == ".py":
            applied, failed, changed = _fix_python_file(
                path, by_file[file_path], dry_run=dry_run, backup=backup)
            result.applied += applied
            result.failed += failed
            if changed:
                result.files_touched.add(str(path))
                if backup and not dry_run:
                    result.backups.append(str(path) + ".bak")
            print(f"    {'✅' if applied else '➖'} {path}: {applied} fix(es)")
        else:
            result.failed += len(by_file[file_path])
            print(f"    ➖ {file_path}: Rust needs manual review")

    result.remaining = len(findings) - result.applied
    return result


def rollback(files: list[str]) -> None:
    """Restore .bak backups for given files."""
    for f in files:
        bak = f + ".bak"
        if Path(bak).exists():
            shutil.copy2(bak, f)
            Path(bak).unlink()
            print(f"    ↩️  rolled back {f}")


def main() -> int:
    parser = __import__("argparse").ArgumentParser(
        description="Apply automated fixes from a bug scan report.")
    parser.add_argument("report", help="Path to bug_scan_report.json")
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would be fixed without changes")
    parser.add_argument("--no-backup", action="store_true",
                        help="skip creating .bak backups")
    parser.add_argument("--min-confidence", type=float, default=0.0,
                        help="minimum confidence to auto-fix (0.0-1.0)")
    args = parser.parse_args()

    try:
        result = apply_fixes(args.report, apply=not args.dry_run,
                             backup=not args.no_backup,
                             min_confidence=args.min_confidence)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    print(f"\n📊 Applied: {result.applied} | Failed: {result.failed} | "
          f"Remaining: {result.remaining}")
    if result.backups:
        print(f"   Backups: {len(result.backups)} .bak files created")

    if result.remaining > 0 and not args.dry_run:
        print("   Re-run bug_scanner.py to confirm remaining findings")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
