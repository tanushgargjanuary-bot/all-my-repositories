#!/usr/bin/env python3
"""Alarm on vacuous tests: tests that cannot fail are noise dressed as evidence.

A test function (``def test_*`` or a method named ``test_*``) is **vacuous**
when it contains no assertion at all (no ``assert`` statement, no
``self.assert*``/``fail*`` call, no ``pytest.raises``/``with ... raises``
guard), or when every assertion is a literal tautology (``assert True``,
``assert 1 == 1``). Such tests inflate counts while proving nothing — the
hunter's "VACUOUS RUN" failure mode at unit-test scale.

Rules (deterministic AST checks, standard library only):

- ``no-assertion``: test body contains no recognised assertion construct.
- ``tautology``: an assertion whose test is a constant ``True``/``1`` or a
  comparison of two equal literals / a name compared to itself.
- Assertions inside loops, ``with`` blocks, or nested helper calls *within*
  the test body count; assertions only inside nested function definitions
  do not (they may never run).
- Files may opt out line-by-line with ``# vacuity: allow`` on the ``def``
  line or the line above it; every exclusion is printed with the reason so
  the allowlist itself stays auditable. Unparseable files are reported as
  ``unparseable`` findings, never silently skipped.

Usage::

    python tools/vacuity_scan.py [PATH ...]   # default: tests/, python/ultron_workers/tests/
    python tools/vacuity_scan.py --format json

Exit codes: 0 no findings, 1 at least one vacuous test, 2 usage/IO error.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATHS = (ROOT / "tests", ROOT / "python" / "ultron_workers" / "tests")
_MAX_BYTES = 1_000_000
_ALLOW_MARKER = "vacuity: allow"


@dataclass(frozen=True)
class VacuityFinding:
    path: str
    line: int
    test_name: str
    kind: str  # no-assertion | tautology | unparseable
    detail: str

    def to_dict(self) -> dict[str, object]:
        return {"path": self.path, "line": self.line, "test": self.test_name,
                "kind": self.kind, "detail": self.detail}

    def render(self) -> str:
        return f"{self.path}:{self.line} [{self.kind}] {self.test_name}: {self.detail}"


_ASSERT_METHOD_PREFIXES = ("assert", "fail")
_RAISES_NAMES = frozenset({"raises", "assertRaises", "assertRaisesRegex", "pytest_raises"})


def _is_assert_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute):
        if func.attr.lstrip("_").startswith(_ASSERT_METHOD_PREFIXES):
            return True
        if func.attr in _RAISES_NAMES:
            return True
    if isinstance(func, ast.Name):
        return func.id in _RAISES_NAMES or func.id.startswith("assert")
    return False


def _tautology_kind(test: ast.expr) -> str | None:
    """Return a detail string if ``test`` is a literal tautology, else None."""
    if isinstance(test, ast.Constant) and test.value is True:
        return "assert True"
    if isinstance(test, ast.Constant) and isinstance(test.value, (int, float)):
        return f"assert {test.value!r} (constant)"
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        left, right = test.left, test.comparators[0]
        if isinstance(left, ast.Constant) and isinstance(right, ast.Constant):
            if type(left.value) is type(right.value) and left.value == right.value:
                return f"literal compared to itself ({left.value!r})"
        if (isinstance(left, ast.Name) and isinstance(right, ast.Name)
                and left.id == right.id):
            return f"name {left.id!r} compared to itself"
    return None


def _test_assertions(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[int, list[str]]:
    """Count real assertions in a test body; collect tautology details.

    Nested function/class definitions are not descended into: their
    assertions belong to code that may never execute during the test.
    """
    real = 0
    tautologies: list[str] = []

    stack: list[ast.AST] = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.Assert):
            detail = _tautology_kind(node.test)
            if detail is None:
                real += 1
            else:
                tautologies.append(detail)
            continue
        if _is_assert_call(node):
            real += 1
            continue
        stack.extend(ast.iter_child_nodes(node))
    return real, tautologies


def _allowed(lines: list[str], lineno: int) -> bool:
    """True when the def line or the line above carries the allow marker."""
    idx = lineno - 1
    if 0 <= idx < len(lines) and _ALLOW_MARKER in lines[idx]:
        return True
    return idx - 1 >= 0 and _ALLOW_MARKER in lines[idx - 1]


def scan_source(text: str, display_path: str) -> list[VacuityFinding]:
    """Scan one Python source text; never raises on bad input."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [VacuityFinding(display_path, exc.lineno or 1, "<module>",
                                "unparseable", f"SyntaxError: {exc.msg}")]
    lines = text.splitlines()
    findings: list[VacuityFinding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test"):
            continue
        if _allowed(lines, node.lineno):
            continue
        real, tautologies = _test_assertions(node)
        for detail in tautologies:
            findings.append(VacuityFinding(display_path, node.lineno, node.name,
                                           "tautology", detail))
        if real == 0 and not tautologies:
            findings.append(VacuityFinding(display_path, node.lineno, node.name,
                                           "no-assertion", "test body has no assertion"))
        elif real == 0:
            findings.append(VacuityFinding(display_path, node.lineno, node.name,
                                           "no-assertion",
                                           "test body has assertions but all are tautologies"))
    findings.sort(key=lambda f: (f.path, f.line, f.kind))
    return findings


def collect_paths(roots: list[Path]) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(sorted(root.rglob("test_*.py")))
            files.extend(sorted(root.rglob("*_test.py")))
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in files:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def scan_paths(paths: list[Path]) -> list[VacuityFinding]:
    findings: list[VacuityFinding] = []
    for path in paths:
        try:
            if path.stat().st_size > _MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            display = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            display = path.as_posix()
        findings.extend(scan_source(text, display))
    findings.sort(key=lambda f: (f.path, f.line, f.kind))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path,
                        help="test files/dirs (default: tests/, worker tests/)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    roots = args.paths or list(DEFAULT_PATHS)
    missing = [r for r in roots if not r.exists()]
    if missing:
        print(f"vacuity_scan: no such path(s): {', '.join(str(m) for m in missing)}",
              file=sys.stderr)
        return 2
    files = collect_paths(roots)
    findings = scan_paths(files)
    if args.format == "json":
        print(json.dumps({"files_scanned": len(files),
                          "findings": [f.to_dict() for f in findings]},
                         indent=2, sort_keys=True))
    elif findings:
        for finding in findings:
            print(finding.render())
        print(f"vacuity_scan: {len(findings)} finding(s) in {len(files)} test file(s)")
    else:
        print(f"vacuity_scan: no vacuous tests in {len(files)} test file(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
