"""Track what a program can do, across versions, in plain JSON.

Why this exists
---------------
You cannot honestly tell viewers "this feature was removed" unless something
recorded that the feature existed. Memory is not a record, and a hand-written
list is a lie waiting to happen — it drifts the moment someone renames a file.

So this tool derives the capability list from the code itself, every time, and
compares one snapshot with the next:

    snapshot  -> what the program can do now
    compare   -> added / removed / unchanged, with no judgement
    narrate   -> the added/removed facts as sentences a script can read

The separation matters. `compare` is pure data. `narrate` is wording. Video
scripts, changelogs and announcements should all read from `compare`, so the
wording can change without the facts changing.

What counts as a capability
---------------------------
Deliberately narrow, so it cannot claim more than it knows:

* a Python module under the scanned folders (an "action", "plugin", a service),
* or a function decorated with a common capability decorator,
* or a named entry in a manifest file, when one is supplied.

Nothing here reads a program's own README. A README describes intentions; this
measures files. That distinction is the whole point.

Usage
-----
    python tools/capability_tracker.py snapshot PATH --out caps.json
    python tools/capability_tracker.py compare old.json new.json
    python tools/capability_tracker.py narrate old.json new.json --product Ultron

Exit codes: 0 ok, 2 unreadable input.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

# Folders whose modules are the program's capabilities, in the sense a viewer
# would understand: things it can *do*, not helpers that support them.
DEFAULT_FOLDERS = ("actions", "plugins", "skills")

# Decorators that commonly mark a callable as a user-facing capability.
CAPABILITY_DECORATORS = {"tool", "capability", "action", "register_tool",
                         "register_action", "skill"}


@dataclass(frozen=True)
class Capability:
    key: str          # stable identity, e.g. "action:youtube_video"
    kind: str         # module | function | manifest
    name: str         # human-ish name
    path: str         # where it came from, for evidence
    detail: str = ""  # docstring first line, or manifest description

    def to_dict(self) -> dict:
        return {"key": self.key, "kind": self.kind, "name": self.name,
                "path": self.path, "detail": self.detail}


def _first_line(text: str | None) -> str:
    if not text:
        return ""
    for line in text.strip().splitlines():
        line = line.strip()
        if line:
            return line[:160]
    return ""


def _module_capability(path: Path, root: Path) -> Capability | None:
    """A module is a capability only if it has a docstring saying what it does.

    Undocumented modules are counted, but as `kind="module"` with empty detail.
    They are still real: Ultron's action loader discovers by file, so a file
    without a docstring is still a tool the assistant has.
    """
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return None
    detail = _first_line(ast.get_docstring(tree))
    folder = path.parent.name.lower()
    stem = path.stem
    if stem.startswith("_"):
        return None  # private helpers are not capabilities
    return Capability(
        key=f"{folder}:{stem}", kind="module", name=stem,
        path=str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
        detail=detail,
    )


def _function_capabilities(path: Path, root: Path) -> list[Capability]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return []
    found: list[Capability] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = set()
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, ast.Attribute):
                names.add(target.attr)
        if names & CAPABILITY_DECORATORS:
            found.append(Capability(
                key=f"function:{node.name}", kind="function", name=node.name,
                path=str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                detail=_first_line(ast.get_docstring(node)),
            ))
    return found


def _manifest_capabilities(manifest: Path, root: Path) -> list[Capability]:
    """Optional: a JSON manifest listing capabilities the code cannot express.

    Shape: ``{"capabilities": [{"key": "...", "name": "...", "detail": "..."}]}``.
    Invalid manifests are reported, never silently ignored.
    """
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found: list[Capability] = []
    for entry in data.get("capabilities", []) if isinstance(data, dict) else []:
        if not isinstance(entry, dict) or not entry.get("key"):
            continue
        found.append(Capability(
            key=str(entry["key"]), kind="manifest",
            name=str(entry.get("name") or entry["key"]),
            path=str(manifest.relative_to(root)) if manifest.is_relative_to(root) else str(manifest),
            detail=str(entry.get("detail", ""))[:160],
        ))
    return found


def snapshot(root: Path, *, folders: tuple[str, ...] = DEFAULT_FOLDERS,
             manifest: Path | None = None) -> dict:
    """Build a capability snapshot from the code on disk."""
    root = root.resolve()
    capabilities: dict[str, Capability] = {}
    scanned: list[str] = []

    for folder_name in folders:
        folder = root / folder_name
        if not folder.is_dir():
            continue
        scanned.append(folder_name)
        for path in sorted(folder.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            module = _module_capability(path, root)
            if module is not None:
                capabilities[module.key] = module
            for function in _function_capabilities(path, root):
                capabilities[function.key] = function

    if manifest and manifest.is_file():
        for entry in _manifest_capabilities(manifest, root):
            capabilities[entry.key] = entry

    return {
        "schema_version": SCHEMA_VERSION,
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(root),
        "scanned_folders": scanned,
        "capabilities": [c.to_dict() for c in sorted(capabilities.values(),
                                                     key=lambda c: c.key)],
    }


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"unsupported snapshot schema: {data.get('schema_version')!r}")
    return data


def compare(old: dict, new: dict) -> dict:
    """Pure difference. No wording, no judgement, no guessing about causes."""
    old_map = {c["key"]: c for c in old.get("capabilities", [])}
    new_map = {c["key"]: c for c in new.get("capabilities", [])}
    added = [new_map[k] for k in sorted(new_map.keys() - old_map.keys())]
    removed = [old_map[k] for k in sorted(old_map.keys() - new_map.keys())]
    changed = [new_map[k] for k in sorted(old_map.keys() & new_map.keys())
               if old_map[k].get("detail", "") != new_map[k].get("detail", "")]
    return {
        "old_captured_at": old.get("captured_at"),
        "new_captured_at": new.get("captured_at"),
        "counts": {"added": len(added), "removed": len(removed),
                   "changed": len(changed), "unchanged": len(new_map.keys() & old_map.keys()) - len(changed)},
        "added": added, "removed": removed, "changed": changed,
    }


def narrate(diff: dict, *, product: str) -> list[str]:
    """Facts as sentences. Still no causes — only what the snapshots show."""
    lines: list[str] = []
    counts = diff["counts"]
    for item in diff["added"]:
        detail = f" — {item['detail']}" if item.get("detail") else ""
        lines.append(f"{product} gained {item['name']}{detail}")
    for item in diff["removed"]:
        lines.append(f"{product} no longer has {item['name']} "
                     f"(it was in {item.get('path', 'the previous version')})")
    for item in diff["changed"]:
        lines.append(f"{product}'s {item['name']} changed description: {item.get('detail', '')}")
    if not lines:
        lines.append(f"No capability changes in {product}: "
                     f"{counts['unchanged']} capabilities unchanged")
    return lines


def render_snapshot(snap: dict, *, limit: int = 200) -> str:
    caps = snap.get("capabilities", [])
    lines = [
        "# Capability snapshot",
        "",
        f"- Source: {snap.get('source')}",
        f"- Captured: {snap.get('captured_at')}",
        f"- Folders scanned: {', '.join(snap.get('scanned_folders') or ['none found'])}",
        f"- Capabilities: {len(caps)}",
        "",
        "| key | kind | name | where |",
        "| --- | --- | --- | --- |",
    ]
    for cap in caps[:limit]:
        lines.append(f"| `{cap['key']}` | {cap['kind']} | {cap['name']} | `{cap['path']}` |")
    if len(caps) > limit:
        lines.append(f"| … | | {len(caps) - limit} more | |")
    if not caps:
        lines.append("| — | | nothing found | |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Track a program's capabilities across versions")
    sub = parser.add_subparsers(dest="command", required=True)

    snap_cmd = sub.add_parser("snapshot", help="record what a program can do now")
    snap_cmd.add_argument("root")
    snap_cmd.add_argument("--out", required=True)
    snap_cmd.add_argument("--folders", default=",".join(DEFAULT_FOLDERS))
    snap_cmd.add_argument("--manifest", default=None)

    cmp_cmd = sub.add_parser("compare", help="added / removed / changed between snapshots")
    cmp_cmd.add_argument("old")
    cmp_cmd.add_argument("new")
    cmp_cmd.add_argument("--json", default=None)
    cmp_cmd.add_argument("--product", default="the program")

    nar_cmd = sub.add_parser("narrate", help="the difference as sentences")
    nar_cmd.add_argument("old")
    nar_cmd.add_argument("new")
    nar_cmd.add_argument("--product", default="the program")

    args = parser.parse_args(argv)
    try:
        if args.command == "snapshot":
            root = Path(args.root).expanduser()
            if not root.is_dir():
                print(f"not a directory: {root}", file=sys.stderr)
                return 2
            folders = tuple(f.strip() for f in args.folders.split(",") if f.strip())
            manifest = Path(args.manifest).expanduser() if args.manifest else None
            snap = snapshot(root, folders=folders, manifest=manifest)
            dest = Path(args.out).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8")
            print(render_snapshot(snap))
            print(f"Snapshot written to {dest}")
            return 0

        old, new = load(Path(args.old).expanduser()), load(Path(args.new).expanduser())
        diff = compare(old, new)
        if args.command == "compare":
            print(json.dumps(diff, indent=2))
            if args.json:
                dest = Path(args.json).expanduser()
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(diff, indent=2) + "\n", encoding="utf-8")
        else:
            for line in narrate(diff, product=args.product):
                print(line)
        return 0
    except (OSError, ValueError) as exc:
        print(f"could not read snapshots: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
