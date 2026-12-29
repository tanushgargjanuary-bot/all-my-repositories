#!/usr/bin/env python3
"""Map every Lean invariant to the Python test that mirrors it.

The Hub proves policy invariants in Lean (``lean/CedarModel.lean``) and
mirrors them exhaustively in Python (``tests/test_cedar_model.py``). The
mirror is only trustworthy while every theorem has a referencing test: a
theorem nobody references can be weakened or deleted without any Python
signal. This tool extracts theorem/lemma names from the Lean source and
requires each name to appear in the test corpus — an unmapped invariant is
reported by name and exits 1.

Deterministic and read-only; standard library only. Name matching is by
exact substring over the concatenated corpus of ``test_*.py`` files, which
is the convention the mirror test already follows (theorem names appear in
test names/docstrings).

Usage::

    python tools/invariant_map.py [--lean PATH] [--tests DIR ...] [--format text|json]

Exit codes: 0 every invariant mapped, 1 unmapped invariants, 2 IO error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LEAN = ROOT / "lean" / "CedarModel.lean"
DEFAULT_TEST_DIRS = (ROOT / "tests", ROOT / "python" / "ultron_workers" / "tests")
_MAX_BYTES = 2_000_000

_THEOREM_RE = re.compile(r"(?m)^[ \t]*(?:theorem|lemma)\s+(\w+)")


def extract_theorems(lean_text: str) -> list[str]:
    """Theorem/lemma names in declaration order, duplicates removed."""
    seen: set[str] = set()
    names: list[str] = []
    for name in _THEOREM_RE.findall(lean_text):
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def collect_corpus(test_dirs: list[Path]) -> tuple[str, int]:
    """Concatenated text of every test_*.py under the dirs, plus file count."""
    chunks: list[str] = []
    count = 0
    for directory in test_dirs:
        if directory.is_file():
            candidates = [directory]
        elif directory.is_dir():
            candidates = sorted(directory.rglob("test_*.py"))
        else:
            candidates = []
        for path in candidates:
            try:
                if path.stat().st_size > _MAX_BYTES:
                    continue
                chunks.append(path.read_text(encoding="utf-8"))
                count += 1
            except (OSError, UnicodeDecodeError):
                continue
    return "\n".join(chunks), count


def find_unmapped(theorems: list[str], corpus: str) -> list[str]:
    """Theorems whose name never appears in the test corpus (sorted)."""
    return sorted(name for name in theorems if name not in corpus)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lean", type=Path, default=DEFAULT_LEAN)
    parser.add_argument("--tests", nargs="*", type=Path, default=None,
                        help="test dirs (default: tests/, worker tests/)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        lean_text = args.lean.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"invariant_map: cannot read lean source: {exc}", file=sys.stderr)
        return 2
    test_dirs = args.tests if args.tests else list(DEFAULT_TEST_DIRS)
    missing = [d for d in test_dirs if not d.exists()]
    if missing:
        print(f"invariant_map: no such test dir(s): {', '.join(str(m) for m in missing)}",
              file=sys.stderr)
        return 2
    theorems = extract_theorems(lean_text)
    if not theorems:
        # Zero theorems would vacuously "pass" — refuse it like any other
        # missing-evidence state instead of reporting a fake all-clear.
        print(f"invariant_map: no theorem/lemma found in {args.lean}; "
              "refusing a vacuous pass", file=sys.stderr)
        return 2
    corpus, file_count = collect_corpus(test_dirs)
    unmapped = find_unmapped(theorems, corpus)
    if args.format == "json":
        print(json.dumps({"theorems": len(theorems), "test_files": file_count,
                          "unmapped": unmapped}, indent=2, sort_keys=True))
    elif unmapped:
        print(f"invariant_map: {len(unmapped)} of {len(theorems)} invariant(s) "
              "have no referencing Python test:")
        for name in unmapped:
            print(f"  - {name}")
    else:
        print(f"invariant_map: all {len(theorems)} invariant(s) mapped "
              f"({file_count} test file(s) searched)")
    return 1 if unmapped else 0


if __name__ == "__main__":
    raise SystemExit(main())
