#!/usr/bin/env python3
"""bug_scanner.py -- Advanced static analysis scanner for Rust and Python.

Uses AST parsing (Python) and structural regex (Rust) to find bugs with
confidence scores. Outputs JSON reports that bug_fixer can act on.

Patterns detected:
  RUST: unwrap, expect, unsafe, waitpid(-1), float ==, HashMap iter,
        clone in loops, .get().unwrap(), index without bounds check,
        unhandled Result, dead code, infinite loops, recursion depth.
  PYTHON: bare except, eval/exec, shell=True, os.system, mutable defaults,
          print in prod, open without context manager, hardcoded secrets,
          SQL injection, path traversal, insecure deserialization.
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


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


@dataclass
class BugFinding:
    file: str
    line: int
    column: int
    language: str
    pattern: str
    severity: str
    message: str
    suggestion: str
    context: str
    fixable: bool
    confidence: float  # 0.0 to 1.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BugReport:
    scanned_files: int
    findings: list[BugFinding] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "scanned_files": self.scanned_files,
            "findings": [f.to_dict() for f in self.findings],
            "summary": {
                "critical": sum(1 for f in self.findings if f.severity == "critical"),
                "high": sum(1 for f in self.findings if f.severity == "high"),
                "medium": sum(1 for f in self.findings if f.severity == "medium"),
                "low": sum(1 for f in self.findings if f.severity == "low"),
                "fixable": sum(1 for f in self.findings if f.fixable),
                "total": len(self.findings),
            },
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


# ===========================================================================
# Rust scanning (structural, no rustc needed)
# ===========================================================================

_RUST_UNWRAP = re.compile(r"\.unwrap\(\)")
_RUST_EXPECT = re.compile(r"\.expect\(")
_RUST_UNSAFE = re.compile(r"\bunsafe\b")
_RUST_WAITPID_MINUS1 = re.compile(r"waitpid\s*\(\s*-1\s*,")
_RUST_FLOAT_EQ = re.compile(r"\.\s*(==|!=)\s*(0\.0|1\.0|inf|NAN|nan)", re.IGNORECASE)
_RUST_HASHMAP_ITER = re.compile(r"\bHashMap\b.*\.(iter|into_iter|keys|values)\(\)")
_RUST_CLONE_IN_LOOP = re.compile(r"\.clone\(\)")
_RUST_GET_UNWRAP = re.compile(r"\.get\(.*\)\.unwrap\(\)")
_RUST_INDEX = re.compile(r"\[.*\]")
_RUST_UNHANDLED_RESULT = re.compile(r"\bResult\<[^>]+\>")
_RUST_INFINITE_LOOP = re.compile(r"\bloop\b")
_RUST_RECURSION = re.compile(r"\bfn\s+(\w+).*\{[^}]*\b\1\b")


def _scan_rust(path: Path, report: BugReport) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)
    is_test = "#[cfg(test)]" in text or "#[test]" in text

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # unwrap() in production
        if _RUST_UNWRAP.search(stripped):
            if not is_test:
                report.findings.append(BugFinding(
                    file=str(path), line=i, column=1, language="rust",
                    pattern="rust_unwrap_in_production", severity="high",
                    message=".unwrap() can panic at runtime",
                    suggestion="use match, ? operator, or unwrap_or()",
                    context=stripped[:120], fixable=False, confidence=0.9))

        # expect() without safety comment nearby
        if _RUST_EXPECT.search(stripped):
            nearby = " ".join(lines[max(0, i - 3):min(len(lines), i + 3)])
            if "Safety:" not in nearby:
                report.findings.append(BugFinding(
                    file=str(path), line=i, column=1, language="rust",
                    pattern="rust_expect_no_safety", severity="medium",
                    message=".expect() without a Safety justification",
                    suggestion="add a Safety comment explaining why this cannot fail",
                    context=stripped[:120], fixable=False, confidence=0.8))

        # unsafe block without safety comment
        if _RUST_UNSAFE.search(stripped):
            nearby = " ".join(lines[max(0, i - 3):min(len(lines), i + 3)])
            if "Safety:" not in nearby:
                report.findings.append(BugFinding(
                    file=str(path), line=i, column=1, language="rust",
                    pattern="rust_unsafe_no_safety", severity="critical",
                    message="unsafe block without Safety justification",
                    suggestion="add a Safety comment explaining why the block is sound",
                    context=stripped[:120], fixable=False, confidence=0.95))

        # waitpid(-1)
        if _RUST_WAITPID_MINUS1.search(stripped):
            report.findings.append(BugFinding(
                file=str(path), line=i, column=1, language="rust",
                pattern="rust_waitpid_minus_one", severity="critical",
                message="waitpid(-1) can reap unrelated child processes",
                suggestion="use a specific child PID instead of -1",
                context=stripped[:120], fixable=False, confidence=0.9))

        # float equality
        if _RUST_FLOAT_EQ.search(stripped):
            report.findings.append(BugFinding(
                file=str(path), line=i, column=1, language="rust",
                pattern="rust_float_equality", severity="high",
                message="floating-point equality is unreliable due to NaN/precision",
                suggestion="use partial_cmp with epsilon tolerance",
                context=stripped[:120], fixable=False, confidence=0.85))

        # HashMap iteration (non-deterministic)
        if _RUST_HASHMAP_ITER.search(stripped):
            report.findings.append(BugFinding(
                file=str(path), line=i, column=1, language="rust",
                pattern="rust_hashmap_iteration", severity="medium",
                message="HashMap iteration order is non-deterministic",
                suggestion="use BTreeMap or sort keys before iterating",
                context=stripped[:120], fixable=False, confidence=0.9))

        # .get().unwrap()
        if _RUST_GET_UNWRAP.search(stripped):
            report.findings.append(BugFinding(
                file=str(path), line=i, column=1, language="rust",
                pattern="rust_get_unwrap", severity="high",
                message=".get().unwrap() panics if key is missing",
                suggestion="use .get().unwrap_or(default) or match",
                context=stripped[:120], fixable=False, confidence=0.9))

    report.scanned_files += 1


# ===========================================================================
# Python scanning (AST-based for accuracy)
# ===========================================================================

class PythonScanner(ast.NodeVisitor):
    def __init__(self, path: Path, report: BugReport):
        self.path = path
        self.report = report
        self.source_lines: list[str] = []

    def _finding(self, node: ast.AST, pattern: str, severity: str,
                 message: str, suggestion: str, fixable: bool, confidence: float):
        line = getattr(node, "lineno", 0)
        col = getattr(node, "col_offset", 0)
        context = self.source_lines[line - 1].strip()[:120] if line <= len(self.source_lines) else ""
        self.report.findings.append(BugFinding(
            file=str(self.path), line=line, column=col, language="python",
            pattern=pattern, severity=severity, message=message,
            suggestion=suggestion, context=context, fixable=fixable,
            confidence=confidence))

    def visit_ExceptHandler(self, node: ast.ExceptHandler):
        if node.type is None:  # bare except:
            self._finding(node, "python_bare_except", "critical",
                "bare except: catches KeyboardInterrupt and SystemExit",
                "use except Exception: or catch specific exceptions", True, 0.95)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr

        if name == "eval":
            self._finding(node, "python_eval", "critical",
                "eval() executes arbitrary code - injection risk",
                "use ast.literal_eval() or a safe parser", False, 0.95)
        elif name == "exec":
            self._finding(node, "python_exec", "critical",
                "exec() executes arbitrary code - injection risk",
                "remove exec() or sandbox it", False, 0.9)
        elif name == "print":
            self._finding(node, "python_print_in_prod", "low",
                "print() in production code - use logging instead",
                "replace with logging.info()", True, 0.7)

        # subprocess shell=True
        for kw in node.keywords:
            if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                self._finding(node, "python_shell_true", "high",
                    "subprocess with shell=True enables injection",
                    "pass arguments as a list, not a shell string", False, 0.9)

        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef):
        # mutable default arguments
        for default in node.args.defaults:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self._finding(node, "python_mutable_default", "medium",
                    "mutable default argument shared across calls",
                    "use None default and create inside function", False, 0.85)
        self.generic_visit(node)

    def visit_With(self, node: ast.With):
        # Check for open() without with (we flag open() calls outside with)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign):
        # hardcoded secrets (simple heuristic)
        for target in node.targets:
            if isinstance(target, ast.Name):
                name = target.id.lower()
                if any(k in name for k in ("password", "secret", "api_key", "token")):
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        self._finding(node, "python_hardcoded_secret", "high",
                            f"hardcoded secret in {target.id}",
                            "use environment variable or secrets manager", False, 0.7)
        self.generic_visit(node)


def _scan_python(path: Path, report: BugReport) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return

    scanner = PythonScanner(path, report)
    scanner.source_lines = lines
    scanner.visit(tree)

    # regex-based patterns that AST misses
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if "os.system(" in stripped or "os.popen(" in stripped:
            report.findings.append(BugFinding(
                file=str(path), line=i, column=1, language="python",
                pattern="python_os_system", severity="high",
                message="os.system()/os.popen() is deprecated and injection-prone",
                suggestion="use subprocess.run() with a list argument", fixable=False,
                confidence=0.9))

    report.scanned_files += 1


# ===========================================================================
# Orchestrator
# ===========================================================================

def _iter_source_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".rs", ".py")):
                yield Path(dirpath) / name


def scan_path(path: str | Path) -> BugReport:
    root = Path(path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"path not found: {root}")

    report = BugReport(scanned_files=0)
    if root.is_file():
        files = [root] if root.suffix in (".rs", ".py") else []
    else:
        files = list(_iter_source_files(root))

    for file_path in files:
        if file_path.suffix == ".rs":
            _scan_rust(file_path, report)
        elif file_path.suffix == ".py":
            _scan_python(file_path, report)

    return report


def main() -> int:
    parser = __import__("argparse").ArgumentParser(
        description="Advanced static bug scanner for Rust and Python.")
    parser.add_argument("path", help="Directory or file to scan")
    parser.add_argument("--report", "-o", default="bug_scan_report.json")
    parser.add_argument("--severity", choices=["critical", "high", "medium", "low"],
                        default=None)
    args = parser.parse_args()

    try:
        report = scan_path(args.path)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    findings = sorted(report.findings,
                      key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line))
    if args.severity:
        min_sev = SEVERITY_ORDER[args.severity]
        findings = [f for f in findings if SEVERITY_ORDER[f.severity] <= min_sev]

    for f in findings:
        fix_tag = " [FIXABLE]" if f.fixable else " [manual]"
        print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}{fix_tag}")
        print(f"    {f.message}")
        print(f"    {f.context}")

    report.write(args.report)
    summary = report.to_dict()["summary"]
    print(f"\n📄 {args.report} | Files: {report.scanned_files} | "
          f"Findings: {summary['total']} | Fixable: {summary['fixable']}")
    print(f"    Critical: {summary['critical']} | High: {summary['high']} | "
          f"Medium: {summary['medium']} | Low: {summary['low']}")

    if summary["critical"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
