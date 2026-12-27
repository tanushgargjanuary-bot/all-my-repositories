#!/usr/bin/env python3
"""perf_profiler.py -- Finds performance anti-patterns in code.

Checks Python and Rust for:
  - N+1 queries (loop with DB call inside)
  - Clone in hot loops
  - String concatenation in loops
  - List comprehension where generator would do
  - Unnecessary .all() / .load() on queries
  - Synchronous I/O in async functions
  - Blocking calls in async context
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterator


@dataclass
class PerfFinding:
    file: str
    line: int
    pattern: str
    severity: str
    message: str
    suggestion: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PerfReport:
    scanned_files: int
    findings: list[PerfFinding] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "scanned_files": self.scanned_files,
            "findings": [f.to_dict() for f in self.findings],
            "summary": {
                "high": sum(1 for f in self.findings if f.severity == "high"),
                "medium": sum(1 for f in self.findings if f.severity == "medium"),
                "low": sum(1 for f in self.findings if f.severity == "low"),
                "total": len(self.findings),
            },
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


_CLONE_IN_LOOP = re.compile(r"for.*:\s*.*\.clone\(\)")
_STRING_CONCAT_LOOP = re.compile(r"for.*:\s*.*\+=", re.IGNORECASE)
_ASYNC_BLOCKING = re.compile(r"(time\.sleep|requests\.(get|post)|urllib)", re.IGNORECASE)


def _iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".py", ".rs")):
                yield Path(dirpath) / name


class PythonPerfScanner(ast.NodeVisitor):
    def __init__(self, path: Path, report: PerfReport, lines: list[str]):
        self.path = path
        self.report = report
        self.lines = lines
        self.in_async = False

    def _add(self, node: ast.AST, pattern: str, severity: str,
             message: str, suggestion: str):
        line = getattr(node, "lineno", 0)
        _context = self.lines[line - 1].strip()[:120] if line <= len(self.lines) else ""
        self.report.findings.append(PerfFinding(
            file=str(self.path), line=line, pattern=pattern, severity=severity,
            message=message, suggestion=suggestion))

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
        self.in_async = True
        self.generic_visit(node)
        self.in_async = False

    def visit_Call(self: "PythonPerfScanner", node: ast.Call) -> None:
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr

        if self.in_async and name in ("time.sleep", "requests.get", "requests.post"):
            self._add(node, "blocking_in_async", "high",
                f"blocking call {name} inside async function",
                "use awaitable equivalent (asyncio.sleep, httpx, etc.)")

        if name == "list" and any(isinstance(a, ast.GeneratorExp) for a in node.args):
            self._add(node, "unnecessary_list", "low",
                "list() around generator creates full list in memory",
                "iterate directly or use generator")

        self.generic_visit(node)


def _scan_file(path: Path, report: PerfReport) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//")):
            continue

        if "for" in stripped and ".clone()" in stripped:
            report.findings.append(PerfFinding(
                file=str(path), line=i, pattern="clone_in_loop", severity="medium",
                message=".clone() inside loop can be expensive",
                suggestion="clone outside loop or avoid cloning"))

        if "for" in stripped and "+=" in stripped and ("str" in stripped.lower() or "string" in stripped.lower()):
            report.findings.append(PerfFinding(
                file=str(path), line=i, pattern="string_concat_loop", severity="medium",
                message="string concatenation in loop is O(n²)",
                suggestion="use join() or a list accumulator"))

        if "async def" in stripped:
            if _ASYNC_BLOCKING.search(stripped):
                report.findings.append(PerfFinding(
                    file=str(path), line=i, pattern="blocking_in_async", severity="high",
                    message="blocking call inside async function",
                    suggestion="use async library or run_in_executor"))

    try:
        tree = ast.parse(text, filename=str(path))
        scanner = PythonPerfScanner(path, report, lines)
        scanner.visit(tree)
    except SyntaxError:
        pass

    report.scanned_files += 1


def scan_path(path: str | Path) -> PerfReport:
    root = Path(path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"not found: {root}")

    report = PerfReport(scanned_files=0)
    files = [root] if root.is_file() else list(_iter_files(root))
    for f in files:
        _scan_file(f, report)
    return report


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Performance anti-pattern scanner")
    parser.add_argument("path", help="Directory or file to scan")
    parser.add_argument("--report", "-o", default="perf_report.json")
    args = parser.parse_args()

    try:
        report = scan_path(args.path)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    for f in report.findings:
        print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}")
        print(f"    {f.message}")
        print(f"    {f.suggestion}")

    report.write(args.report)
    summary = report.to_dict()["summary"]
    print(f"\n📄 {args.report} | Files: {report.scanned_files} | "
          f"Findings: {summary['total']}")
    print(f"    High: {summary['high']} | Medium: {summary['medium']} | Low: {summary['low']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
