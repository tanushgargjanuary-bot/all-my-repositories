#!/usr/bin/env python3
"""doc_generator.py -- Auto-generates documentation from source code.

Scans Python and Rust files and writes markdown docs:
  - Python: modules, classes, functions with signatures and docstrings
  - Rust: modules, functions, structs, enums with signatures

Output: docs/ directory with one .md per source file.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path
from typing import Iterator


def _iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".py", ".rs")):
                yield Path(dirpath) / name


def _python_doc(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return ""

    lines = [f"# {path.name}", "", "Auto-generated documentation.", ""]
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            args = ", ".join(a.arg for a in node.args.args)
            ret = ""
            if node.returns:
                ret = " -> " + ast.unparse(node.returns)
            doc = ast.get_docstring(node) or ""
            lines.append(f"## `{node.name}({args}){ret}`")
            if doc:
                lines.append("")
                lines.append(doc)
            lines.append("")
        elif isinstance(node, ast.ClassDef):
            lines.append(f"## class `{node.name}`")
            doc = ast.get_docstring(node) or ""
            if doc:
                lines.append("")
                lines.append(doc)
            lines.append("")
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                    args = ", ".join(a.arg for a in item.args.args if a.arg != "self")
                    lines.append(f"### `{item.name}({args})`")
                    mdoc = ast.get_docstring(item) or ""
                    if mdoc:
                        lines.append("")
                        lines.append(mdoc)
                    lines.append("")
    return "\n".join(lines)


def _rust_doc(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    lines = [f"# {path.name}", "", "Auto-generated documentation.", ""]
    for m in re.finditer(r"(pub\s+)?(fn|struct|enum)\s+(\w+)", text):
        kind = m.group(2)
        name = m.group(3)
        lines.append(f"## `{kind} {name}`")
        lines.append("")
    return "\n".join(lines)


def generate_docs(target: Path, dry_run: bool = False) -> None:
    if target.is_file():
        files = [target]
    else:
        files = list(_iter_files(target))

    for path in files:
        stub = _python_doc(path) if path.suffix == ".py" else _rust_doc(path)
        out_dir = path.parent / "docs"
        out = out_dir / f"{path.stem}.md"
        if dry_run:
            print(f"would write: {out}")
            continue
        out_dir.mkdir(exist_ok=True)
        out.write_text(stub, encoding="utf-8")
        print(f"✅ wrote: {out}")


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Auto-generate documentation")
    parser.add_argument("target", help="Directory or file to document")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would be written; write nothing")
    args = parser.parse_args()
    generate_docs(Path(args.target).resolve(), dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
