#!/usr/bin/env python3
"""Diff two model scans and fingerprint them so stale conclusions expire.

Model discovery produces a scan (on-disk models plus loopback servers), and
downstream choices — tier selection, capability claims, setup presets — are
derived from it. When the disk changes, yesterday's conclusions silently
apply to today's machines. This tool makes scan drift a named receipt:

- Each entry is identified by ``provider_id:name`` when present (the
  ``LocalModel.model_id`` convention), else by ``path``/``location``, else by
  its canonical JSON. Duplicate identities get deterministic ``#2``… suffixes.
- Each entry's **fingerprint** is the SHA-256 of its canonical JSON (keys
  sorted, so key order in the file cannot fake a change). The scan's
  fingerprint chains the sorted ``identity:fingerprint`` lines.
- ``changed`` = identity present in both scans, fingerprint differs;
  ``invalidated`` = scan fingerprints differ, i.e. any cached conclusion
  drawn from the old scan must be recomputed.

Read-only, standard library only, bounded by the input files' size.

Usage::

    python tools/scan_diff.py OLD.json NEW.json [--format text|json]

Exit codes: 0 scans identical, 1 scans differ, 2 input/parse error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

_MAX_BYTES = 20_000_000


def canonical_json(value: object) -> str:
    """Canonical JSON: sorted keys, tight separators — order cannot fake drift."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def entry_fingerprint(entry: dict) -> str:
    return hashlib.sha256(canonical_json(entry).encode("utf-8")).hexdigest()[:16]


def entry_identity(entry: dict) -> str:
    provider = entry.get("provider_id")
    name = entry.get("name")
    if isinstance(provider, str) and isinstance(name, str) and provider and name:
        return f"{provider}:{name}"
    for key in ("path", "location"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return value
    return canonical_json(entry)


def normalise_scan(data: object) -> dict[str, str]:
    """Scan JSON -> {identity: fingerprint}, duplicates suffixed deterministically.

    Accepts a bare list of entries or an object wrapping one under
    ``models``/``entries``/``results``. Raises ValueError otherwise.
    """
    entries: object
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = None
        for key in ("models", "entries", "results"):
            if isinstance(data.get(key), list):
                entries = data[key]
                break
        if entries is None:
            raise ValueError("scan object must wrap entries under models/entries/results")
    else:
        raise ValueError("scan JSON must be a list or an object wrapping a list")
    assert isinstance(entries, list)
    result: dict[str, str] = {}
    seen: dict[str, int] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("scan entries must be JSON objects")
        identity = entry_identity(entry)
        count = seen.get(identity, 0) + 1
        seen[identity] = count
        key = identity if count == 1 else f"{identity}#{count}"
        result[key] = entry_fingerprint(entry)
    return result


def scan_fingerprint(normalised: dict[str, str]) -> str:
    lines = "\n".join(f"{identity}:{fp}" for identity, fp in sorted(normalised.items()))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class ScanDiff:
    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[tuple[str, str, str], ...]  # (identity, old_fp, new_fp)
    unchanged: int
    old_fingerprint: str
    new_fingerprint: str

    @property
    def invalidated(self) -> bool:
        """True when cached conclusions from the old scan must be recomputed."""
        return self.old_fingerprint != self.new_fingerprint

    def to_dict(self) -> dict[str, object]:
        return {"added": list(self.added), "removed": list(self.removed),
                "changed": [{"identity": i, "old": o, "new": n}
                            for i, o, n in self.changed],
                "unchanged": self.unchanged,
                "old_fingerprint": self.old_fingerprint,
                "new_fingerprint": self.new_fingerprint,
                "invalidated": self.invalidated}


def diff_scans(old: dict[str, str], new: dict[str, str]) -> ScanDiff:
    old_ids, new_ids = set(old), set(new)
    changed = tuple((identity, old[identity], new[identity])
                    for identity in sorted(old_ids & new_ids)
                    if old[identity] != new[identity])
    return ScanDiff(
        added=tuple(sorted(new_ids - old_ids)),
        removed=tuple(sorted(old_ids - new_ids)),
        changed=changed,
        unchanged=len((old_ids & new_ids) - {c[0] for c in changed}),
        old_fingerprint=scan_fingerprint(old),
        new_fingerprint=scan_fingerprint(new),
    )


def _load(path: Path) -> dict[str, str]:
    if path.stat().st_size > _MAX_BYTES:
        raise ValueError(f"scan file too large (> {_MAX_BYTES} bytes): {path}")
    return normalise_scan(json.loads(path.read_text(encoding="utf-8")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old", type=Path, help="earlier scan JSON")
    parser.add_argument("new", type=Path, help="later scan JSON")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        diff = diff_scans(_load(args.old), _load(args.new))
    except (OSError, ValueError) as exc:
        print(f"scan_diff: invalid scan input: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(diff.to_dict(), indent=2, sort_keys=True))
    elif not diff.invalidated:
        print(f"scan_diff: scans identical (fingerprint {diff.old_fingerprint}), "
              f"{diff.unchanged} unchanged entr{'y' if diff.unchanged == 1 else 'ies'}")
    else:
        for identity in diff.added:
            print(f"+ added    {identity}")
        for identity in diff.removed:
            print(f"- removed  {identity}")
        for identity, old_fp, new_fp in diff.changed:
            print(f"~ changed  {identity} ({old_fp} -> {new_fp})")
        print(f"scan_diff: fingerprint {diff.old_fingerprint} -> {diff.new_fingerprint}; "
              f"{len(diff.added)} added, {len(diff.removed)} removed, "
              f"{len(diff.changed)} changed, {diff.unchanged} unchanged — "
              "cached conclusions from the old scan are invalidated")
    return 1 if diff.invalidated else 0


if __name__ == "__main__":
    raise SystemExit(main())
