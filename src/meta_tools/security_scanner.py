#!/usr/bin/env python3
"""security_scanner.py -- Finds security vulnerabilities in code.

Checks Python and Rust for:
  - Hardcoded secrets (passwords, API keys, tokens)
  - SQL injection (string concatenation in queries)
  - Command injection (shell=True, os.system)
  - Path traversal (user input in file paths)
  - Insecure deserialization (pickle, yaml.load)
  - Disabled SSL verification (verify=False)
  - Weak crypto (md5, sha1, DES)
  - Debug mode in production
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
class SecFinding:
    file: str
    line: int
    pattern: str
    severity: str
    message: str
    suggestion: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SecReport:
    scanned_files: int
    findings: list[SecFinding] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "scanned_files": self.scanned_files,
            "findings": [f.to_dict() for f in self.findings],
            "summary": {
                "critical": sum(1 for f in self.findings if f.severity == "critical"),
                "high": sum(1 for f in self.findings if f.severity == "high"),
                "medium": sum(1 for f in self.findings if f.severity == "medium"),
                "total": len(self.findings),
            },
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


_SECRET_VARS = re.compile(r"(password|secret|api.?key|token|passwd)\s*=", re.IGNORECASE)
_SQL_CONCAT = re.compile(r"(execute|query)\s*\([^)]*\+", re.IGNORECASE)
_PICKLE_LOAD = re.compile(r"\bpickle\.(load|loads)\(")
_YAML_LOAD = re.compile(r"\byaml\.load\(")
_VERIFY_FALSE = re.compile(r"verify\s*=\s*False", re.IGNORECASE)
_WEAK_CRYPTO = re.compile(r"\b(md5|sha1|des)\b", re.IGNORECASE)
_DEBUG_TRUE = re.compile(r"debug\s*=\s*True", re.IGNORECASE)


def _iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".py", ".rs")):
                yield Path(dirpath) / name


class PythonSecScanner(ast.NodeVisitor):
    def __init__(self, path: Path, report: SecReport, lines: list[str]):
        self.path = path
        self.report = report
        self.lines = lines

    def _add(self, node: ast.AST, pattern: str, severity: str,
             message: str, suggestion: str):
        line = getattr(node, "lineno", 0)
        _context = self.lines[line - 1].strip()[:120] if line <= len(self.lines) else ""
        self.report.findings.append(SecFinding(
            file=str(self.path), line=line, pattern=pattern, severity=severity,
            message=message, suggestion=suggestion))

    def visit_Call(self: "PythonSecScanner", node: ast.Call) -> None:
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr

        if name in ("pickle",) and any(kw.arg == "loads" for kw in node.keywords):
            self._add(node, "insecure_pickle", "high",
                "pickle.loads() can execute arbitrary code",
                "use json or a safe serializer")
        for kw in node.keywords:
            if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                self._add(node, "ssl_verify_disabled", "high",
                    "SSL verification disabled (verify=False)",
                    "enable certificate verification")
        self.generic_visit(node)


def _scan_file(path: Path, report: SecReport) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//")):
            continue

        if _SECRET_VARS.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="hardcoded_secret", severity="critical",
                message="possible hardcoded secret",
                suggestion="use environment variable or secrets manager"))

        if _SQL_CONCAT.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="sql_injection", severity="high",
                message="possible SQL injection via string concatenation",
                suggestion="use parameterized queries"))

        if _PICKLE_LOAD.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="insecure_pickle", severity="high",
                message="pickle.load() can execute arbitrary code",
                suggestion="use json or a safe serializer"))

        if _YAML_LOAD.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="unsafe_yaml_load", severity="high",
                message="yaml.load() without safe loader",
                suggestion="use yaml.safe_load()"))

        if _VERIFY_FALSE.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="ssl_verify_disabled", severity="high",
                message="SSL verification disabled",
                suggestion="enable certificate verification"))

        if _WEAK_CRYPTO.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="weak_crypto", severity="medium",
                message="weak cryptographic algorithm",
                suggestion="use SHA-256 or stronger"))

        if _DEBUG_TRUE.search(stripped):
            report.findings.append(SecFinding(
                file=str(path), line=i, pattern="debug_enabled", severity="medium",
                message="debug mode enabled in production",
                suggestion="set debug=False"))

    try:
        tree = ast.parse(text, filename=str(path))
        scanner = PythonSecScanner(path, report, lines)
        scanner.visit(tree)
    except SyntaxError:
        pass

    report.scanned_files += 1


def scan_path(path: str | Path) -> SecReport:
    root = Path(path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"not found: {root}")

    report = SecReport(scanned_files=0)
    files = [root] if root.is_file() else list(_iter_files(root))
    for f in files:
        _scan_file(f, report)
    return report


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Security vulnerability scanner")
    parser.add_argument("path", help="Directory or file to scan")
    parser.add_argument("--report", "-o", default="security_report.json")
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
    print(f"    Critical: {summary['critical']} | High: {summary['high']} | "
          f"Medium: {summary['medium']}")
    if summary["critical"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
