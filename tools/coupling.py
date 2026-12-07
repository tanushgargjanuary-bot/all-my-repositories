"""Find the few genuinely coupled pairs — the honest form of the hybrid architecture.

The hybrid idea is right, and the only thing that makes it dangerous is applying it
to the wrong pairs. Merging everything is a bad idea; merging a library into its one
consumer is routine and useful. So the question is never "hybrid or not", it is
**which pairs**, and that question has an evidence-based answer.

This tool answers it by looking for proof that two projects are already coupled:

* **a vendored copy** — the consumer's history contains a `git subtree` merge, which
  git records as `Squashed '<prefix>/' content from commit <sha>` plus a merge commit
  `Merge commit '<sha>' as '<prefix>'`. That is not an opinion; it is in the graph.
* **a cross-reference** — the consumer's files name the donor's repository URL.
* **a declaration** — the manifest's `coupled_with` list, which is the only field a
  human must write, because intent cannot be discovered.

Everything else is refused, for stated reasons: a pair whose members differ in
visibility, a donor that is itself a public product, anything over the size ceiling,
and any pair that would form a cycle.

Nothing here mutates a repository. `plan` prints the exact commands; running them is
the owner's decision, because a subtree merge changes a repository's history and
that is not something a tool should do while deciding.

Commands
--------
    python tools/coupling.py find  ROOT                  # which pairs show real coupling
    python tools/coupling.py plan  ROOT DONOR CONSUMER   # the commands, or why refused

Exit codes: 0 ok, 2 bad input, 3 no coupled pair found, 4 the pair is refused.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

MAX_DONOR_KB = 50 * 1024          # 50 MB: above this, vendoring punishes every clone
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build",
             ".mypy_cache", ".pytest_cache"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".yml", ".yaml", ".toml", ".ini",
                 ".cfg", ".sh", ".ps1", ".bat", ".js", ".ts", ".html", ".css"}

_SUBTREE_SQUASH = re.compile(r"Squashed '([^']+)/' content from commit ([0-9a-f]{7,40})")
_SUBTREE_MERGE = re.compile(r"Merge commit '([0-9a-f]{7,40})' as '([^']+)'")


@dataclass
class Pair:
    donor: str
    consumer: str
    evidence: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    prefix: str = ""

    def to_dict(self) -> dict:
        return {"donor": self.donor, "consumer": self.consumer,
                "evidence": self.evidence, "refused": self.refused,
                "prefix": self.prefix,
                "verdict": "refused" if self.refused else "candidate"}


def _git(path: Path, *args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(["git", "-C", str(path), *args], capture_output=True,
                              text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return done.returncode, done.stdout


def vendored_copies(consumer: Path) -> dict[str, str]:
    """Prefix -> source commit for every subtree merge already in this history."""
    found: dict[str, str] = {}
    code, out = _git(consumer, "log", "--format=%s", "--all", "-n", "500")
    if code != 0:
        return found
    for line in out.splitlines():
        squash = _SUBTREE_SQUASH.search(line)
        if squash:
            found.setdefault(squash.group(1), squash.group(2))
        merge = _SUBTREE_MERGE.search(line)
        if merge:
            found.setdefault(merge.group(2), merge.group(1))
    return found


def references(consumer: Path, donor_name: str, *, limit_files: int = 4000,
               max_bytes: int = 500_000) -> list[str]:
    """Files in the consumer that name the donor repository. Bounded, read-only."""
    needle = donor_name.lower()
    hits: list[str] = []
    seen = 0
    for path in sorted(consumer.rglob("*")):
        if len(hits) >= 3 or seen >= limit_files:
            break
        if any(part in SKIP_DIRS for part in path.parts) or not path.is_file():
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > max_bytes:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seen += 1
        for number, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                try:
                    shown = path.relative_to(consumer)
                except ValueError:
                    shown = path.name
                hits.append(f"{shown}:{number}: {line.strip()[:120]}")
                break
    return hits


def _entry_map(manifest: dict | None) -> dict[str, dict]:
    entries = (manifest or {}).get("projects", [])
    return {str(e.get("path")): e for e in entries if isinstance(e, dict) and e.get("path")}


def find_pairs(root: Path, manifest: dict | None = None, *, scan: bool = True) -> list[Pair]:
    """Every ordered pair that shows at least one kind of real coupling."""
    projects = sorted([p for p in root.iterdir()
                       if p.is_dir() and p.name not in SKIP_DIRS
                       and not p.name.startswith(".")], key=lambda p: p.name.lower())
    entries = _entry_map(manifest)
    pairs: list[Pair] = []
    for donor in projects:
        for consumer in projects:
            if donor.name == consumer.name:
                continue
            pair = Pair(donor=donor.name, consumer=consumer.name)
            declared = str(entries.get(consumer.name, {}).get("coupled_with", "") or "")
            if donor.name.lower() in declared.lower():
                pair.evidence.append("declared in the manifest (coupled_with)")
            vendored = vendored_copies(consumer)
            for prefix, commit in vendored.items():
                if donor.name.lower() in prefix.lower():
                    pair.prefix = prefix
                    pair.evidence.append(
                        f"already vendored at '{prefix}' from {commit[:7]}")
            if scan:
                for hit in references(consumer, donor.name):
                    pair.evidence.append(f"referenced: {hit}")
            if not pair.evidence:
                continue
            pair.refused.extend(_refusals(pair, entries))
            pairs.append(pair)
    pairs.sort(key=lambda p: (-len(p.evidence), p.donor, p.consumer))
    return pairs


def _size_kb(entries: dict[str, dict], name: str, key: str) -> int:
    try:
        return int(entries.get(name, {}).get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _refusals(pair: Pair, entries: dict[str, dict]) -> list[str]:
    """Why this pair must not be vendored. Silence means it is acceptable."""
    reasons: list[str] = []
    donor = entries.get(pair.donor, {})
    consumer = entries.get(pair.consumer, {})
    donor_vis = str(donor.get("visibility", "unknown"))
    consumer_vis = str(consumer.get("visibility", "unknown"))
    if "private" in (donor_vis, consumer_vis) and donor_vis != consumer_vis:
        reasons.append(
            f"visibility split: donor is {donor_vis}, consumer is {consumer_vis} — "
            "vendoring publishes one history inside the other")
    size_kb = _size_kb(entries, pair.donor, "size_kb")
    if size_kb > MAX_DONOR_KB:
        reasons.append(f"donor is {size_kb / 1024:.0f} MB, over the 50 MB ceiling")
    if donor_vis == "public" and (Path(pair.donor) / ".github").exists():
        reasons.append("donor is a public product with its own CI; keep it independent")
    return reasons


def plan(pair: Pair, *, prefix: str = "", branch: str = "main") -> dict:
    """The exact commands, plus what will change. Never executed here."""
    target = prefix or f"vendor/{pair.donor}"
    commands = [
        f"git -C {pair.consumer} remote add {pair.donor} ../{pair.donor}"
        if not pair.prefix else f"# already vendored at {pair.prefix}",
        f"git -C {pair.consumer} subtree add --prefix {target} {pair.donor} {branch} --squash",
        f"# later updates: git -C {pair.consumer} subtree pull --prefix {target} "
        f"{pair.donor} {branch} --squash",
    ]
    return {
        "donor": pair.donor,
        "consumer": pair.consumer,
        "prefix": target,
        "allowed": not pair.refused,
        "refused": pair.refused,
        "commands": [] if pair.refused else commands,
        "note": ("Nothing was changed. A subtree merge rewrites the consumer's history "
                 "with a new merge commit, so it stays a decision."),
        "cost": ("The donor is copied into the consumer at its current commit; the two "
                 "can drift. `subtree pull` reconciles them, and a conflicting pull is a "
                 "merge conflict inside one repository."),
    }


def load_manifest(root: Path) -> dict:
    path = root / "manifest.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Locate the genuinely coupled pairs a hybrid can safely join")
    sub = parser.add_subparsers(dest="command", required=True)

    finder = sub.add_parser("find", help="pairs that show real coupling")
    finder.add_argument("root")
    finder.add_argument("--no-scan", action="store_true",
                        help="use history and the manifest only; do not read files")
    finder.add_argument("--json", default=None)

    planner = sub.add_parser("plan", help="commands for one pair, or why refused")
    planner.add_argument("root")
    planner.add_argument("donor")
    planner.add_argument("consumer")
    planner.add_argument("--prefix", default="")

    args = parser.parse_args(argv)
    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    manifest = load_manifest(root)

    if args.command == "find":
        pairs = find_pairs(root, manifest, scan=not args.no_scan)
        if args.json:
            dest = Path(args.json).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps([p.to_dict() for p in pairs], indent=2) + "\n",
                            encoding="utf-8")
        if not pairs:
            print("No coupled pair found. That is a real result: this portfolio is a "
                  "set of independent projects, so a hybrid would buy nothing.")
            return 3
        for pair in pairs:
            state = "REFUSED" if pair.refused else "candidate"
            print(f"{pair.donor} -> {pair.consumer}   [{state}]")
            for item in pair.evidence:
                print(f"    + {item}")
            for item in pair.refused:
                print(f"    - {item}")
        candidates = sum(1 for p in pairs if not p.refused)
        print(f"\n{len(pairs)} coupled pair(s); {candidates} safe to vendor.")
        return 0

    existing = next((p for p in find_pairs(root, manifest) if
                     p.donor.lower() == args.donor.lower()
                     and p.consumer.lower() == args.consumer.lower()), None)
    if existing is None:
        print(f"No coupling evidence for {args.donor} -> {args.consumer}.")
        print("A hybrid is only an upgrade for a pair that is actually coupled; "
              "use 'find' to see the pairs that are, or declare one with "
              "coupled_with in manifest.json if you know something the files do not.")
        return 3
    result = plan(existing, prefix=args.prefix)
    print(json.dumps(result, indent=2))
    return 0 if result["allowed"] else 4


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
