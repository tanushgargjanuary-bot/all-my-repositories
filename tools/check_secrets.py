#!/usr/bin/env python3
"""Fail when tracked files contain secret-shaped content.

This is a defence-in-depth pre-commit/CI check that reuses the runtime
redaction patterns in :mod:`odp_core.redaction`. It is deliberately *not* a
secret scanner: it catches obvious committed credentials (private-key blocks,
provider tokens, URL-embedded passwords, ``PASSWORD=...`` assignments) so a
mistake does not reach a shared branch.

Usage::

    python tools/check_secrets.py            # scan git-tracked files
    python tools/check_secrets.py PATH ...   # scan explicit paths

Exit code 0 means no match; 1 means at least one offender was found. Findings
print the path and the *pattern labels* only — never the matched value.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from odp_core.redaction import HIGH_CONFIDENCE_LABELS, redact  # noqa: E402

# Binary/large files are not scanned; they are not where credentials usually live
# and decoding them would be slow or unsafe.
_MAX_BYTES = 512_000

# Test fixtures deliberately contain fake secrets and fake DSNs to prove the
# redaction/exclusion logic works. A commit gate that refuses to let the filter
# be tested is a broken gate, so those files are excluded from *this* check.
# They remain covered by the runtime redaction and are not shipped.
EXCLUDED_PREFIXES = ("tests/",)

# A lock file and a build manifest pin third-party code, so a credential pasted into
# one is a real leak rather than a fixture. They are large, so the size cap alone
# would skip them; that is the gap this list closes.
ALWAYS_SCANNED_NAMES = ("requirements-lock.txt", "requirements-dev.txt", "pyproject.toml")


def tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files"],
        capture_output=True, text=True, check=True,
    )
    return [ROOT / name for name in result.stdout.split()]


def scan(paths: list[Path]) -> list[tuple[str, tuple[str, ...]]]:
    offenders: list[tuple[str, tuple[str, ...]]] = []
    for path in paths:
        try:
            relative = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            relative = path.as_posix()
        if relative.startswith(EXCLUDED_PREFIXES):
            continue
        if not path.is_file():
            continue
        always = path.name in ALWAYS_SCANNED_NAMES
        if not always and path.stat().st_size > _MAX_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        _, labels = redact(text)
        strong = tuple(label for label in labels if label in HIGH_CONFIDENCE_LABELS)
        if strong:
            offenders.append((relative, strong))
    return offenders


def main(argv: list[str]) -> int:
    paths = [Path(arg) for arg in argv] if argv else tracked_files()
    offenders = scan(paths)
    if offenders:
        print("secret-shaped content detected in:")
        for name, labels in offenders:
            print(f"  - {name} [{', '.join(labels)}]")
        print("Remove or rotate the credential; do not commit it.")
        return 1
    print(f"no secret-shaped content detected in {len(paths)} file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
