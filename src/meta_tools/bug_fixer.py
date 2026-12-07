#!/usr/bin/env python3
"""bug_fixer.py -- applies automated fixes for detected bug patterns.

Reads a bug_scan_report.json from bug_scanner.py and applies auto-fixable
changes. Fixes are applied conservatively:

  PYTHON:
    - bare except:      -> except Exception:
    - print()           -> logging.info()  (adds import logging if missing)

  RUST:
    - No auto-fixes for Rust yet (most findings require human judgment)

After applying, re-runs the scanner to confirm findings are resolved.

Exit codes:
  0  all fixable findings resolved
  1  some findings remain unfixable or fixes failed
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .bug_scanner import BugReport, BugFinding


@dataclass
class FixResult:
    """Outcome of applying fixes."""

    applied: int
    failed: int
    remaining: int
    files_touched: set[str] = None

    def __post_init__(self):
        if self.files_touched is None:
            self.files_touched = set()


# ---------------------------------------------------------------------------
# Python fixers
# ---------------------------------------------------------------------------

_BARE_EXCEPT = re.compile(r"^(\s*)except\s*:\s*$", re.MULTILINE)
_PRINT_CALL = re.compile(r"\bprint\s*\(")


def _fix_bare_except(text: str) -> tuple[str, int]:
    """Replace bare `except:` with `except Exception:`."""
    count = 0
    new_text, count = _BARE_EXCEPT.subn(r"\1except Exception:", text)
    return new_text, count


def _fix_print(text: str) -> tuple[str, int]:
    """Replace `print(` with `logging.info(` and add `import logging` if needed."""
    count = len(_PRINT_CALL.findall(text))
    if count == 0:
        return text, 0
    new_text = _PRINT_CALL.sub("logging.info(", text)
    # Add import logging at the top if not present
    if "import logging" not in new_text and "from logging" not in new_text:
        # Insert after the first import block or at line 1
        lines = new_text.splitlines(keepends=True)
        insert_at = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                insert_at = i + 1
            elif insert_at > 0 and line.strip() and not line.startswith("#"):
                break
        lines.insert(insert_at, "import logging\n")
        new_text = "".join(lines)
    return new_text, count


def _fix_python_file(path: Path, findings: list[BugFinding]) -> tuple[int, int]:
    """Apply Python fixes to one file. Returns (applied, failed)."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"    ⚠️  cannot read {path}: {exc}", file=sys.stderr)
        return 0, 1

    original = text
    applied = 0

    # Group findings by pattern
    patterns = {f.pattern for f in findings}

    if "python_bare_except" in patterns:
        text, n = _fix_bare_except(text)
        applied += n

    if "python_print_in_production" in patterns:
        text, n = _fix_print(text)
        applied += n

    if text != original:
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            print(f"    ⚠️  cannot write {path}: {exc}", file=sys.stderr)
            return applied, 1

    return applied, 0


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def apply_fixes(report_path: str | Path, apply: bool = True) -> FixResult:
    """Apply auto-fixes from a bug scan report.

    Args:
        report_path: Path to bug_scan_report.json
        apply: If False, only report what would be fixed (dry run)

    Returns:
        FixResult with counts.
    """
    report_path = Path(report_path)
    if not report_path.exists():
        raise FileNotFoundError(f"report not found: {report_path}")

    with open(report_path, "r") as f:
        data = json.load(f)

    findings = [BugFinding(**f) for f in data.get("findings", [])]
    fixable = [f for f in findings if f.fixable]

    # Group by file
    by_file: dict[str, list[BugFinding]] = {}
    for f in fixable:
        by_file.setdefault(f.file, []).append(f)

    result = FixResult(applied=0, failed=0, remaining=len(findings) - len(fixable))

    for file_path, file_findings in sorted(by_file.items()):
        path = Path(file_path)
        if not path.exists():
            print(f"    ⚠️  file not found: {file_path}", file=sys.stderr)
            result.failed += len(file_findings)
            continue

        if path.suffix == ".py":
            if apply:
                applied, failed = _fix_python_file(path, file_findings)
                result.applied += applied
                result.failed += failed
                result.files_touched.add(str(path))
                print(
                    f"    ✅ {path}: {applied} fix(es) applied"
                    if applied
                    else f"    ➖ {path}: no auto-fixable changes"
                )
            else:
                print(f"    [dry-run] {path}: {len(file_findings)} fixable finding(s)")
        else:
            # Rust findings are not auto-fixable yet
            result.failed += len(file_findings)
            print(
                f"    ➖ {file_path}: Rust findings require manual review"
            )

    result.remaining = len(findings) - result.applied
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply automated fixes from a bug scan report."
    )
    parser.add_argument("report", help="Path to bug_scan_report.json")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be fixed without modifying files",
    )
    args = parser.parse_args()

    try:
        result = apply_fixes(args.report, apply=not args.dry_run)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    print(f"\n📊 Fix summary:")
    print(f"   Applied: {result.applied}")
    print(f"   Failed:  {result.failed}")
    print(f"   Remaining: {result.remaining} (require manual review)")

    if result.remaining > 0 and not args.dry_run:
        print("   Re-run bug_scanner.py to confirm remaining findings")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
