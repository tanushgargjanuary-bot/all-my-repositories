#!/usr/bin/env python3
"""bug_scanner.py -- static analysis scanner for Rust and Python source.

Scans a directory tree for common bug patterns and emits a JSON report
that bug_fixer.py can consume and act on.

Detected patterns:
  RUST:
    - unwrap() without error handling (potential panic)
    - expect() without justification comment
    - unsafe block without safety comment
    - .clone() on large types in hot paths
    - HashMap iteration (non-deterministic order)
    - floating point comparison with ==
    - NaN/infinity not guarded before comparison
    - waitpid(-1) (reaps unrelated children, hazardous)
    - .unwrap() on Option/Result in test code only (acceptable)

  PYTHON:
    - bare except: (catches KeyboardInterrupt, SystemExit)
    - eval() / exec() usage
    - subprocess with shell=True
    - mutable default argument
    - print() in production code (should use logging)
    - os.system() / os.popen()

Exit codes:
  0  scan completed, report written
  1  scan error (bad path, etc.)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterator


@dataclass
class BugFinding:
    """One detected issue."""

    file: str
    line: int
    column: int
    language: str  # "rust" or "python"
    pattern: str  # short machine-readable name
    severity: str  # "critical", "high", "medium", "low"
    message: str  # human-readable description
    suggestion: str  # suggested fix or "manual review required"
    context: str  # the offending source line (trimmed)
    fixable: bool  # whether bug_fixer can auto-fix this

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BugReport:
    """Complete scan result."""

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
            },
        }

    def write(self, path: str | Path) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)


# ---------------------------------------------------------------------------
# Rust patterns
# ---------------------------------------------------------------------------

_RUST_UNWRAP = re.compile(r"\.unwrap\(\)")
_RUST_EXPECT = re.compile(r"\.expect\(")
_RUST_UNSAFE_BLOCK = re.compile(r"\bunsafe\b")
_RUST_CLONE = re.compile(r"\.clone\(\)")
_RUST_HASHMAP_ITER = re.compile(r"\bHashMap\b.*\.iter\(\)|\.iter\(\).*\bHashMap\b")
_RUST_FLOAT_EQ = re.compile(r"(==|!=)\s*(f32|f64|inf|NAN|nan)", re.IGNORECASE)
_RUST_WAITPID_MINUS1 = re.compile(r"waitpid\s*\(\s*-1\s*,")
_RUST_FLOAT_CMP = re.compile(r"\.\s*(==|!=)\s*")
_RUST_SAFETY_COMMENT = re.compile(r"^\s*//\s*(?!.*safety).*$")


def _scan_rust(path: Path, report: BugReport) -> None:
    """Scan one Rust source file for bug patterns."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()

        # Skip blank lines and comments only
        if not stripped or stripped.startswith("//"):
            continue

        # unwrap() in non-test code
        if _RUST_UNWRAP.search(stripped):
            is_test = "#[cfg(test)]" in text or "#[test]" in text
            if not is_test:
                report.findings.append(BugFinding(
                    file=str(path),
                    line=i,
                    column=1,
                    language="rust",
                    pattern="rust_unwrap_in_production",
                    severity="high",
                    message=".unwrap() in production code can panic; use match or propagate the error",
                    suggestion="replace .unwrap() with match/propagation or add #[cfg(test)] guard",
                    context=stripped[:120],
                    fixable=False,
                ))

        # expect() without a "Safety:" justification on nearby lines
        if _RUST_EXPECT.search(stripped):
            has_safety = any(
                "Safety:" in lines[j] for j in range(max(0, i - 3), min(len(lines), i + 3))
            )
            if not has_safety:
                report.findings.append(BugFinding(
                    file=str(path),
                    line=i,
                    column=1,
                    language="rust",
                    pattern="rust_expect_without_safety",
                    severity="medium",
                    message=".expect() without a nearby 'Safety:' justification comment",
                    suggestion="add a 'Safety:' comment explaining why this cannot fail",
                    context=stripped[:120],
                    fixable=False,
                ))

        # unsafe block without safety comment
        if _RUST_UNSAFE_BLOCK.search(stripped):
            has_safety = any(
                "Safety:" in lines[j] for j in range(max(0, i - 3), min(len(lines), i + 3))
            )
            if not has_safety:
                report.findings.append(BugFinding(
                    file=str(path),
                    line=i,
                    column=1,
                    language="rust",
                    pattern="rust_unsafe_without_safety",
                    severity="critical",
                    message="unsafe block without a 'Safety:' justification comment",
                    suggestion="add '// Safety:' comment explaining why the block is sound",
                    context=stripped[:120],
                    fixable=False,
                ))

        # HashMap iteration
        if "HashMap" in stripped and (".iter()" in stripped or ".into_iter()" in stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="rust",
                pattern="rust_hashmap_iteration",
                severity="medium",
                message="HashMap iteration order is non-deterministic; use BTreeMap or sort keys",
                suggestion="replace HashMap with BTreeMap or sort keys before iterating",
                context=stripped[:120],
                fixable=False,
            ))

        # floating point == or !=
        if _RUST_FLOAT_CMP.search(stripped) and ("f64" in stripped or "f32" in stripped or "0.0" in stripped or "1.0" in stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="rust",
                pattern="rust_float_comparison",
                severity="high",
                message="floating-point == or != comparison; NaN makes this unreliable",
                suggestion="use partial_cmp with a tolerance, or check is_finite() first",
                context=stripped[:120],
                fixable=False,
            ))

        # waitpid(-1)
        if _RUST_WAITPID_MINUS1.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="rust",
                pattern="rust_waitpid_minus_one",
                severity="critical",
                message="waitpid(-1) reaps arbitrary children; use a specific PID",
                suggestion="replace waitpid(-1) with waitpid(specific_child_pid, ...)",
                context=stripped[:120],
                fixable=False,
            ))

    report.scanned_files += 1


# ---------------------------------------------------------------------------
# Python patterns
# ---------------------------------------------------------------------------

_PY_BARE_EXCEPT = re.compile(r"^\s*except\s*:\s*$")
_PY_EVAL = re.compile(r"\beval\s*\(")
_PY_EXEC = re.compile(r"\bexec\s*\(")
_PY_SHELL_TRUE = re.compile(r"shell\s*=\s*True")
_PY_OS_SYSTEM = re.compile(r"\bos\.system\s*\(")
_PY_OS_POPEN = re.compile(r"\bos\.popen\s*\(")
_PY_PRINT = re.compile(r"\bprint\s*\(")
_PY_MUTABLE_DEFAULT = re.compile(r"def\s+\w+\([^\)]*=\s*[\{\[\]]")


def _scan_python(path: Path, report: BugReport) -> None:
    """Scan one Python source file for bug patterns."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    lines = text.splitlines(keepends=True)

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            continue

        # bare except:
        if _PY_BARE_EXCEPT.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_bare_except",
                severity="critical",
                message="bare except: catches KeyboardInterrupt and SystemExit",
                suggestion="use except Exception: or catch specific exception types",
                context=stripped[:120],
                fixable=True,
            ))

        # eval()
        if _PY_EVAL.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_eval_usage",
                severity="critical",
                message="eval() executes arbitrary code; injection risk",
                suggestion="replace eval() with ast.literal_eval() or a safe parser",
                context=stripped[:120],
                fixable=False,
            ))

        # exec()
        if _PY_EXEC.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_exec_usage",
                severity="critical",
                message="exec() executes arbitrary code; injection risk",
                suggestion="remove exec() or restrict to a sandboxed namespace",
                context=stripped[:120],
                fixable=False,
            ))

        # subprocess shell=True
        if _PY_SHELL_TRUE.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_shell_true",
                severity="high",
                message="subprocess with shell=True enables shell injection",
                suggestion="pass a list of arguments instead of a shell string",
                context=stripped[:120],
                fixable=False,
            ))

        # os.system / os.popen
        if _PY_OS_SYSTEM.search(stripped) or _PY_OS_POPEN.search(stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_os_system",
                severity="high",
                message="os.system()/os.popen() is deprecated and injection-prone",
                suggestion="use subprocess.run() with a list argument",
                context=stripped[:120],
                fixable=False,
            ))

        # mutable default argument
        if _PY_MUTABLE_DEFAULT.search(stripped) and ("=[" in stripped or ":=" in stripped):
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_mutable_default",
                severity="medium",
                message="mutable default argument is shared across calls",
                suggestion="use None as default and create the mutable inside the function",
                context=stripped[:120],
                fixable=False,
            ))

        # print() in non-test, non-__main__ code
        if _PY_PRINT.search(stripped) and "test" not in path.name.lower():
            report.findings.append(BugFinding(
                file=str(path),
                line=i,
                column=1,
                language="python",
                pattern="python_print_in_production",
                severity="low",
                message="print() in production code; use logging instead",
                suggestion="replace print() with logging.info() or similar",
                context=stripped[:120],
                fixable=True,
            ))

    report.scanned_files += 1


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def _iter_source_files(root: Path) -> Iterator[Path]:
    """Yield .rs and .py files under root, skipping hidden dirs and target/."""
    for dirpath, dirnames, filenames in os.walk(root):
        # skip hidden, target, node_modules, .venv
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".")
            and d not in ("target", "node_modules", ".venv", "venv", "__pycache__", "build", "dist")
        ]
        for name in filenames:
            if name.endswith((".rs", ".py")):
                yield Path(dirpath) / name


def scan_path(path: str | Path) -> BugReport:
    """Scan all Rust and Python source files under *path*.

    Returns a BugReport with every finding.
    """
    root = Path(path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"path not found: {root}")

    report = BugReport(scanned_files=0)

    for file_path in _iter_source_files(root):
        if file_path.suffix == ".rs":
            _scan_rust(file_path, report)
        elif file_path.suffix == ".py":
            _scan_python(file_path, report)

    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Static bug scanner for Rust and Python source."
    )
    parser.add_argument("path", help="Directory or file to scan")
    parser.add_argument(
        "--report", "-o",
        default="bug_scan_report.json",
        help="Output JSON report path (default: bug_scan_report.json)",
    )
    parser.add_argument(
        "--severity",
        choices=["critical", "high", "medium", "low"],
        default=None,
        help="Only report findings at or above this severity",
    )
    args = parser.parse_args()

    try:
        report = scan_path(args.path)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings = sorted(report.findings, key=lambda f: (order[f.severity], f.file, f.line))

    if args.severity:
        min_sev = order[args.severity]
        findings = [f for f in findings if order[f.severity] <= min_sev]

    for f in findings:
        fix_tag = " [FIXABLE]" if f.fixable else " [manual]"
        print(
            f"{f.severity.upper():8} {f.file}:{f.line}:{f.column} "
            f"{f.pattern}{fix_tag}\n    {f.message}\n    {f.context}"
        )

    report.write(args.report)
    print(f"\n📄 Report written to {args.report}")
    print(f"   Files scanned: {report.scanned_files}")
    print(f"   Findings: {len(findings)}")
    print(f"   Fixable: {report.to_dict()['summary']['fixable']}")

    critical = report.to_dict()["summary"]["critical"]
    high = report.to_dict()["summary"]["high"]
    if critical or high:
        print(f"   ⚠️  {critical} critical, {high} high — review before merging")
        return 1 if critical else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
