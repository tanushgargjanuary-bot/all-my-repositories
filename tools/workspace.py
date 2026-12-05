"""Turn a pile of repositories into one codebase — without merging them.

The idea the owner actually wants
--------------------------------
"More control of the repos when they just become files." That is a real want, and
it is not the same as *one repository*. Most of what people call monorepo control
comes from **local layout**, not from shared git history:

* grep across everything at once,
* one command that sees every project's state,
* one standard applied everywhere,
* cross-project answers ("which of my repos import this library?"),
* editing a dependency and its caller in one place.

None of that needs the histories merged, and all of it survives having twenty
separate repositories.

What merging buys that a workspace does not
-------------------------------------------
One atomic commit spanning two projects. That is genuinely useful for tightly
coupled packages (a library and its consumers) and actively harmful for
independent projects, because every unrelated change shares one history, one
CI run and one blast radius.

So this tool provides the control half, and the decision document keeps the
honest comparison. It is not a half-measure: `manifest`, `status` and `grep`
work whether the projects are separate repos or folders in one repo, so a later
merge decision does not throw the work away.

Layout it expects
-----------------
A workspace directory holding one clone (or folder) per project:

    workspace/
      project-a/      <- its own .git, its own remote, its own visibility
      project-b/
      manifest.json   <- optional: the policy layer

The manifest is what makes the workspace a *system* rather than a directory.
Without it, everything is guessed from the filesystem; with it, names, visibility
rules and ownership are stated once and checked.

Commands
--------
    python tools/workspace.py manifest PATH          # learn what is there
    python tools/workspace.py sync PATH              # manifest + visibility from GitHub
    python tools/workspace.py status PATH            # one table: branch, dirt, drift
    python tools/workspace.py grep PATH PATTERN      # search every project at once

Why `sync` exists
-----------------
A manifest that only a human maintains is a chore, and a chore gets skipped — the
manifest then lies. `sync` removes most of that work: it reads the real facts
(name, visibility, size, last push) from the GitHub CLI and from each local `.git`
remote, and writes them into the manifest. What a human alone knows — owner and
notes — is preserved and never invented. If `gh` is missing or logged out, the
manifest is still written from local facts and the affected rows say so; the
command never pretends it fetched something it did not.

Exit codes: 0 ok, 2 unreadable workspace, 3 sync could not reach GitHub,
4 something needs attention (status).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
MANIFEST_NAME = "manifest.json"
STALE_AFTER_DAYS = 180


@dataclass
class Project:
    name: str
    path: Path
    kind: str                      # "git" | "folder"
    folder: str = ""               # the directory name; the manifest's stable key
    remote: str = ""
    branch: str = ""
    visibility: str = "unknown"    # from the manifest, or "unknown"
    dirty_files: int = 0
    ahead: int = 0
    behind: int = 0
    last_commit: str = ""
    has_ci: bool = False
    has_agents_md: bool = False
    notes: list[str] = field(default_factory=list)
    size_kb: int = 0               # from GitHub, when sync could reach it
    last_push: str = ""            # from GitHub, when sync could reach it
    stale: bool = False            # no push in STALE_AFTER_DAYS

    def to_dict(self) -> dict:
        return {
            "name": self.name, "kind": self.kind, "remote": self.remote,
            "branch": self.branch, "visibility": self.visibility,
            "dirty_files": self.dirty_files, "ahead": self.ahead,
            "behind": self.behind, "last_commit": self.last_commit,
            "has_ci": self.has_ci, "has_agents_md": self.has_agents_md,
            "notes": self.notes, "size_kb": self.size_kb,
            "last_push": self.last_push, "stale": self.stale,
        }


def _git(path: Path, *args: str) -> tuple[int, str]:
    """Run git in one project. Never raises: a broken repo is data, not a crash."""
    try:
        result = subprocess.run(["git", "-C", str(path), *args],
                                capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return result.returncode, result.stdout.strip()


def _is_git(path: Path) -> bool:
    code, _ = _git(path, "rev-parse", "--is-inside-work-tree")
    return code == 0


def repo_key(remote: str) -> str:
    """The repository name from a remote URL, lower-cased: `.../Foo.git` -> `foo`."""
    text = (remote or "").strip().rstrip("/")
    if not text:
        return ""
    if text.endswith(".git"):
        text = text[:-4]
    name = text.rsplit("/", 1)[-1]
    return name.lower()


def _gh_json(run, *args: str) -> tuple[bool, object, str]:
    """Run a command and parse JSON. Absence of `gh`, or being logged out, is data.

    `run` is injected so the tests never touch the network and never need `gh`.
    """
    try:
        done = run(list(args))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, None, f"could not run gh: {exc}"
    if done is None:
        return False, None, "no output from gh"
    code = getattr(done, "returncode", 1)
    if code != 0:
        message = (getattr(done, "stderr", "") or getattr(done, "stdout", "") or "").strip()
        return False, None, (message.splitlines()[0][:200] if message
                             else f"gh exited {code}")
    try:
        return True, json.loads(getattr(done, "stdout", "") or "null"), ""
    except ValueError as exc:
        return False, None, f"gh output was not JSON: {exc}"


def _default_gh_run(args: list[str]):
    return subprocess.run(["gh", *args], capture_output=True, text=True,
                          timeout=120, check=False)


def github_facts(*, run=None, owner: str = "") -> tuple[dict, str]:
    """Read name, visibility, size and last push for every repo, keyed by lower-case name.

    Returns the facts and a one-line note about whether they are real. A caller that
    gets an empty dict and a note has learned something true: GitHub was not asked, or
    refused. It has not learned that there are no repositories.
    """
    run = run or _default_gh_run
    target = owner or "@me"
    ok, data, message = _gh_json(run, "repo", "list", target, "--limit", "500",
                                 "--json", "name,isPrivate,diskUsage,pushedAt,description")
    if not ok:
        return {}, f"GitHub facts unavailable: {message}"
    if not data:
        # An empty list with exit code 0 is not proof that the account has no
        # repositories: an unauthenticated or token-scoped `gh` answers exactly
        # this way. Treat it as "unknown", never as "none".
        return {}, ("GitHub returned an empty repository list for "
                    f"{target} — treated as unknown, not as 'no repositories'")
    facts: dict = {}
    for entry in data or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        facts[str(entry["name"]).lower()] = {
            "name": str(entry["name"]),
            "visibility": "private" if entry.get("isPrivate") else "public",
            "size_kb": int(entry.get("diskUsage") or 0),
            "last_push": str(entry.get("pushedAt") or ""),
            "description": str(entry.get("description") or ""),
        }
    return facts, f"GitHub facts read for {len(facts)} repositories"


def _days_since(stamp: str) -> int | None:
    """Age in days of an ISO-8601 UTC timestamp, or None when it cannot be read."""
    if not stamp:
        return None
    text = stamp.strip().replace("Z", "+00:00")
    try:
        then = datetime.fromisoformat(text)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - then).days)


def discover(root: Path, manifest: dict | None = None) -> list[Project]:
    """One Project per immediate subdirectory. Never descends into nesting."""
    manifest = manifest or {}
    entries = {e.get("path", ""): e for e in manifest.get("projects", [])
               if isinstance(e, dict)}
    projects: list[Project] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in {"node_modules", "__pycache__", ".venv"}:
            continue
        is_git = _is_git(child)
        project = Project(name=child.name, path=child, folder=child.name,
                          kind="git" if is_git else "folder")
        meta = entries.get(child.name) or entries.get(f"./{child.name}") or {}
        project.visibility = str(meta.get("visibility", "unknown"))
        if meta.get("name"):
            project.name = str(meta["name"])
        if meta.get("size_kb"):
            project.size_kb = int(meta["size_kb"])
        if meta.get("last_push"):
            project.last_push = str(meta["last_push"])
            age = _days_since(project.last_push)
            if age is not None and age >= STALE_AFTER_DAYS:
                project.stale = True
                project.notes.append(f"no push in {age} days")
        project.has_ci = (child / ".github" / "workflows").is_dir()
        project.has_agents_md = (child / "AGENTS.md").is_file()
        if is_git:
            project.branch = _git(child, "rev-parse", "--abbrev-ref", "HEAD")[1]
            project.remote = _git(child, "remote", "get-url", "origin")[1]
            project.last_commit = _git(child, "log", "-1", "--format=%cI %s")[1][:120]
            project.dirty_files = len([line for line in _git(child, "status", "--porcelain")[1].splitlines() if line])
            counts = _git(child, "rev-list", "--left-right", "--count", "HEAD...@{u}")[1]
            if counts:
                parts = counts.split()
                if len(parts) == 2 and all(p.isdigit() for p in parts):
                    project.ahead, project.behind = int(parts[0]), int(parts[1])
        else:
            project.notes.append("not a git repository: history and remotes unknown")
        if project.visibility == "unknown":
            project.notes.append("visibility not declared in the manifest")
        if not project.has_agents_md:
            project.notes.append("no AGENTS.md: an agent will guess its rules")
        projects.append(project)
    return projects


def build_manifest(root: Path) -> dict:
    """Write down what is here, so later changes are visible as changes."""
    manifest_path = root / MANIFEST_NAME
    existing: dict = {}
    if manifest_path.is_file():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
    known = {e.get("path"): e for e in existing.get("projects", [])
             if isinstance(e, dict) and e.get("path")}
    projects = []
    for project in discover(root, existing):
        # Keyed by folder, never by display name: a renamed project must not lose
        # the fields only a human can supply.
        previous = known.get(project.folder, {})
        projects.append({
            "path": project.folder,
            "name": project.name,
            "kind": project.kind,
            # Carry forward what only a human knows.
            "visibility": previous.get("visibility", project.visibility),
            "owner": previous.get("owner", "owner"),
            "notes": previous.get("notes", ""),
            # Machine facts, refreshed when a source can prove them.
            "size_kb": previous.get("size_kb", 0),
            "last_push": previous.get("last_push", ""),
            # Pairs a human declares as coupled; `tools/coupling.py` reads this.
            "coupled_with": previous.get("coupled_with", ""),
        })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
        "projects": projects,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def owner_from_remotes(root: Path) -> str:
    """The most common GitHub owner among the projects' remotes, or "".

    This is how `sync` avoids the `@me` trap: the remotes name the owner even when
    the CLI cannot answer for itself.
    """
    counts: dict[str, int] = {}
    for project in discover(root):
        remote = project.remote or ""
        marker = "github.com"
        if marker not in remote:
            continue
        tail = remote.split(marker, 1)[1].lstrip(":/")
        parts = [part for part in tail.split("/") if part]
        if parts:
            counts[parts[0]] = counts.get(parts[0], 0) + 1
    if not counts:
        return ""
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def sync(root: Path, *, run=None, owner: str = "") -> tuple[dict, str]:
    """Write the manifest from evidence: local git remotes plus GitHub, if reachable.

    Nothing here is destructive. Visibility and identity come from GitHub when it
    answers; owner and notes stay as a human left them. Where a project has no GitHub
    counterpart, its visibility becomes `undeclared` rather than a guess.
    """
    owner = owner or owner_from_remotes(root)
    facts, note = github_facts(run=run, owner=owner)
    manifest_path = root / MANIFEST_NAME
    existing: dict = {}
    if manifest_path.is_file():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
    known = {e.get("path"): e for e in existing.get("projects", [])
             if isinstance(e, dict) and e.get("path")}
    projects = []
    matched = 0
    for project in discover(root, existing):
        previous = known.get(project.folder, {})
        fact = facts.get(repo_key(project.remote) or project.folder.lower(), {})
        entry = {
            "path": project.folder,
            "name": fact.get("name") or previous.get("name") or project.name,
            "kind": project.kind,
            "visibility": fact.get("visibility") or previous.get("visibility", "undeclared"),
            "owner": previous.get("owner", "owner"),
            "notes": previous.get("notes", ""),
            "remote": project.remote,
            "size_kb": int(fact.get("size_kb") or previous.get("size_kb", 0) or 0),
            "last_push": str(fact.get("last_push") or previous.get("last_push", "") or ""),
            "coupled_with": previous.get("coupled_with", ""),
        }
        if fact:
            matched += 1
        elif not facts:
            # No GitHub answer at all: say so instead of writing a confident guess.
            entry["visibility"] = previous.get("visibility", "undeclared")
        if fact.get("description") and not entry["notes"]:
            entry["notes"] = str(fact["description"])[:200]
        projects.append(entry)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
        "source": "github" if facts else "local",
        "projects": projects,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = (f"{note}; {matched} of {len(projects)} project folder(s) matched a "
               f"GitHub repository" if facts else note)
    return manifest, summary


def status(root: Path) -> tuple[list[Project], bool]:
    """Return projects and whether anything needs the owner's attention."""
    manifest_path = root / MANIFEST_NAME
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            manifest = {}
    projects = discover(root, manifest)
    needs_attention = any(
        p.dirty_files or p.behind or p.notes for p in projects)
    return projects, needs_attention


def render_status(projects: list[Project], root: Path) -> str:
    lines = [
        "# Workspace status",
        "",
        f"- Root: {root}",
        f"- Projects: {len(projects)}",
        "",
        "| project | kind | branch | dirty | ahead/behind | CI | AGENTS.md | visibility | notes |",
        "| --- | --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for p in projects:
        drift = f"{p.ahead}/{p.behind}" if (p.ahead or p.behind) else "—"
        if p.size_kb >= 1024:
            notes_prefix = f"{p.size_kb / 1024:.0f} MB; "
        elif p.size_kb:
            notes_prefix = f"{p.size_kb} KB; "
        else:
            notes_prefix = ""
        if p.stale:
            notes_prefix += "stale; "
        notes = notes_prefix + ("; ".join(p.notes[:2]) or "") or "—"
        if len(notes) > 46:
            notes = notes[:43] + "…"
        lines.append(
            f"| {p.name} | {p.kind} | {p.branch or '—'} | {p.dirty_files or '—'} "
            f"| {drift} | {'yes' if p.has_ci else 'no'} "
            f"| {'yes' if p.has_agents_md else 'no'} | {p.visibility} | {notes} |")
    if not projects:
        lines.append("| — | | | | | | | | no projects found |")
    return "\n".join(lines) + "\n"


def grep(root: Path, pattern: str, *, projects: list[Project] | None = None,
         ignore: tuple[str, ...] = (".git", "node_modules", "__pycache__",
                                    ".venv", "dist", "build")) -> list[dict]:
    """Search every project at once, and say which project each hit is in."""
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"bad pattern: {exc}") from exc
    hits: list[dict] = []
    for project in projects or discover(root):
        for path in project.path.rglob("*"):
            if not path.is_file():
                continue
            if any(part in ignore for part in path.parts):
                continue
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".zip",
                                        ".gz", ".pdf", ".mp4", ".mp3", ".webp"}:
                continue
            try:
                if path.stat().st_size > 2 * 1024 * 1024:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    hits.append({
                        "project": project.name,
                        "path": str(path.relative_to(root)),
                        "line": number,
                        "text": line.strip()[:200],
                    })
    return hits


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="One codebase view over many repositories, without merging them")
    sub = parser.add_subparsers(dest="command", required=True)

    man = sub.add_parser("manifest", help="write manifest.json describing this workspace")
    man.add_argument("root")

    syn = sub.add_parser("sync", help="manifest from evidence: local remotes + GitHub")
    syn.add_argument("root")
    syn.add_argument("--owner", default="",
                     help="GitHub owner; default is the logged-in account")

    stat = sub.add_parser("status", help="one table of every project's state")
    stat.add_argument("root")
    stat.add_argument("--json", default=None)
    stat.add_argument("--strict", action="store_true",
                      help="exit 4 when something needs attention")

    gr = sub.add_parser("grep", help="search all projects at once")
    gr.add_argument("root")
    gr.add_argument("pattern")
    gr.add_argument("--json", default=None)

    args = parser.parse_args(argv)
    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    try:
        if args.command == "manifest":
            manifest = build_manifest(root)
            print(f"Wrote {root / MANIFEST_NAME} with {len(manifest['projects'])} projects.")
            for entry in manifest["projects"]:
                print(f"  {entry['path']}  ({entry['kind']}, {entry['visibility']})")
            return 0

        if args.command == "sync":
            manifest, summary = sync(root, owner=args.owner)
            print(f"Wrote {root / MANIFEST_NAME} with {len(manifest['projects'])} projects.")
            print(summary)
            print("  source: " + str(manifest.get("source", "local")))
            for entry in manifest["projects"]:
                print(f"  {entry['path']}  ({entry['kind']}, {entry['visibility']})")
            return 0 if manifest.get("source") == "github" else 3

        if args.command == "status":
            projects, attention = status(root)
            print(render_status(projects, root))
            if args.json:
                dest = Path(args.json).expanduser()
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps([p.to_dict() for p in projects], indent=2) + "\n",
                                encoding="utf-8")
            return 4 if (attention and args.strict) else 0

        hits = grep(root, args.pattern)
        for hit in hits:
            print(f"{hit['path']}:{hit['line']}: {hit['text']}")
        print(f"\n{len(hits)} match(es) across "
              f"{len({h['project'] for h in hits})} project(s)")
        if args.json:
            dest = Path(args.json).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(hits, indent=2) + "\n", encoding="utf-8")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
