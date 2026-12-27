#!/usr/bin/env python3
"""test_generator.py -- Auto-generates tests from source code.

Scans Python and Rust source files and writes test stubs:
  - Python: unittest functions for every public function/class
  - Rust: #[test] functions for every public fn

Output goes to a tests/ directory next to the source. Safe to re-run —
existing test files are never overwritten.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path
from typing import Iterator


def _iter_python_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith(".py"):
                yield Path(dirpath) / name


def _iter_rust_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith(".rs"):
                yield Path(dirpath) / name


def _python_test_stub(path: Path) -> str:
    """Generate unittest stubs for all public functions/classes in a Python file."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return ""

    module_name = path.stem
    lines = [
        f"# Auto-generated tests for {path.name}",
        "import unittest",
        f"from {module_name} import *",
        "",
    ]

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            args = ", ".join(a.arg for a in node.args.args if a.arg != "self")
            lines.extend([
                f"class Test{node.name.capitalize()}(unittest.TestCase):",
                f"    def test_{node.name}(self):",
                f"        # TODO: write assertions for {node.name}({args})",
                "        self.assertTrue(True)",
                "",
            ])
        elif isinstance(node, ast.ClassDef):
            methods = [m.name for m in node.body
                       if isinstance(m, ast.FunctionDef) and not m.name.startswith("_")]
            lines.append(f"class Test{node.name}(unittest.TestCase):")
            if methods:
                for m in methods:
                    lines.extend([
                        f"    def test_{m}(self):",
                        f"        # TODO: test {node.name}.{m}()",
                        "        self.assertTrue(True)",
                    ])
            else:
                lines.append("    def test_placeholder(self):")
                lines.append("        self.assertTrue(True)")
            lines.append("")

    return "\n".join(lines)


def _rust_test_stub(path: Path) -> str:
    """Generate #[test] stubs for all public fns in a Rust file."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    fns = re.findall(r"pub\s+(?:async\s+)?fn\s+(\w+)\s*\(([^)]*)\)", text)
    _mod_name = path.stem

    lines = [
        "#[cfg(test)]",
        "mod tests {",
        "    use super::*;",
        "",
    ]
    for name, args in fns:
        clean_args = ", ".join(a.split(":")[-1].strip() for a in args.split(",") if a.strip())
        lines.extend([
            "    #[test]",
            f"    fn test_{name}() {{",
            f"        // TODO: write assertions for {name}({clean_args})",
            "        assert!(true);",
            "    }",
            "",
        ])
    lines.append("}")
    return "\n".join(lines)


def generate_tests(target: Path, dry_run: bool = False) -> None:
    if target.is_file():
        files = [target]
    else:
        files = list(_iter_python_files(target)) + list(_iter_rust_files(target))

    for path in files:
        if path.suffix == ".py":
            stub = _python_test_stub(path)
            test_dir = path.parent / "tests"
            out = test_dir / f"test_{path.name}"
        elif path.suffix == ".rs":
            stub = _rust_test_stub(path)
            out = path.parent / f"test_{path.name}"
        else:
            continue

        if out.exists():
            print(f"⏭️  skip (exists): {out}")
            continue

        if dry_run:
            print(f"would write: {out}")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(stub, encoding="utf-8")
        print(f"✅ wrote: {out}")


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Auto-generate test stubs")
    parser.add_argument("target", help="Directory or file to generate tests for")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would be written; write nothing")
    args = parser.parse_args()
    generate_tests(Path(args.target).resolve(), dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
