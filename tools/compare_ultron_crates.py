#!/usr/bin/env python3
"""Compare the Rust crates in `ultron` against the copy embedded in `Ultron-Jarvis`.

Run this on a machine where BOTH repos are cloned (e.g. your Windows PC):

    python tools/compare_ultron_crates.py <path-to-ultron> <path-to-Ultron-Jarvis> --out crate-diff.md

It walks `crates/` (and `native/`) in both trees and reports, per crate and
per file: identical, different, only in ultron, only in Ultron-Jarvis.
Exit code 0 means the comparison ran; differences are findings, not errors.
Exit code 2 means a path was missing or invalid.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree(root: Path) -> dict[str, str]:
    """Map relative path -> sha256 for every file under root (symlinks skipped)."""
    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            try:
                out[str(path.relative_to(root))] = _hash(path)
            except OSError:
                out[str(path.relative_to(root))] = "<unreadable>"
    return out


def compare(ultron_root: Path, jarvis_root: Path) -> dict[str, dict[str, int]]:
    """Return per-area counts: {name: {identical, different, only_ultron, only_jarvis}}."""
    areas: dict[str, dict[str, int]] = {}
    names: set[str] = set()
    for base in (ultron_root, jarvis_root):
        crates = base / "crates"
        if crates.is_dir():
            names.update(p.name for p in crates.iterdir() if p.is_dir())
    names.add("native")
    for name in sorted(names):
        left = _tree(ultron_root / "crates" / name) if name != "native" else _tree(ultron_root / "native")
        right = _tree(jarvis_root / "crates" / name) if name != "native" else _tree(jarvis_root / "native")
        counts = {"identical": 0, "different": 0, "only_ultron": 0, "only_jarvis": 0}
        for rel in sorted(set(left) | set(right)):
            if rel in left and rel in right:
                counts["identical" if left[rel] == right[rel] else "different"] += 1
            elif rel in left:
                counts["only_ultron"] += 1
            else:
                counts["only_jarvis"] += 1
        areas[name] = counts
    return areas


def render_markdown(areas: dict[str, dict[str, int]], ultron_root: Path, jarvis_root: Path) -> str:
    lines = [
        "# Ultron crate diff: `ultron` vs `Ultron-Jarvis` embedded copy",
        "",
        f"- ultron: `{ultron_root}`",
        f"- Ultron-Jarvis: `{jarvis_root}`",
        "",
        "| Area | Identical | Different | Only in ultron | Only in Ultron-Jarvis |",
        "|---|---:|---:|---:|---:|",
    ]
    totals = {"identical": 0, "different": 0, "only_ultron": 0, "only_jarvis": 0}
    for name, counts in areas.items():
        lines.append(
            f"| {name} | {counts['identical']} | {counts['different']} | "
            f"{counts['only_ultron']} | {counts['only_jarvis']} |"
        )
        for key in totals:
            totals[key] += counts[key]
    lines.append(
        f"| **Total** | **{totals['identical']}** | **{totals['different']}** | "
        f"**{totals['only_ultron']}** | **{totals['only_jarvis']}** |"
    )
    lines += [
        "",
        "Reading this: `Different` + `Only in ultron` = canonical-only work to fold into the keeper. "
        "`Only in Ultron-Jarvis` = product-side additions. All-zero differences = the embedded copy matches canonical.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ultron", type=Path, help="local clone of tanushgargjanuary-bot/ultron")
    parser.add_argument("jarvis", type=Path, help="local clone of tanushgargjanuary-bot/Ultron-Jarvis")
    parser.add_argument("--out", type=Path, default=None, help="also write a Markdown report here")
    args = parser.parse_args(argv)
    for label, path in (("ultron", args.ultron), ("Ultron-Jarvis", args.jarvis)):
        if not path.is_dir():
            print(f"error: {label} path does not exist or is not a directory: {path}", file=sys.stderr)
            return 2
    areas = compare(args.ultron, args.jarvis)
    report = render_markdown(areas, args.ultron, args.jarvis)
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
