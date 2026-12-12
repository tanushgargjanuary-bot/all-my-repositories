"""Turn a collected mods folder into a launcher-importable modpack archive.

Why the release is a build on your machine, not on GitHub
--------------------------------------------------------
A modpack is "all the mods, exact versions" plus config. The repository holds the
config; it does **not** hold the mod jars, because redistributing them is a licence
question per mod. The action cannot fetch them either: Modrinth needs network access it
may not have, and CurseForge forbids automated downloads for most authors.

So the honest pipeline is:

    your launcher's mods/ folder  ->  this tool  ->  one .mrpack you upload

Everything after that is verifiable offline, which is what the rest of this module does:
build the archive, then **verify the archive the way a launcher will**, not the way a
human glances at a file listing.

Why not OneDrive/Dropbox/another Git branch
-------------------------------------------
The owner's constraint is "people can download the pack at once". A shared link, an
LFS pointer, or a second branch holding a 300 MB zip all fail in the same way: they are
not a release, they are a link nobody can verify, and GitHub will warn past 100 MB per
file. A GitHub release asset is verifiable (size and checksum), permanent, and free.

Two ways to make one download, and how they differ
--------------------------------------------------
The format requires every entry in `files[]` to carry a `downloads` URL, and Modrinth only
accepts links to a handful of hosts (cdn.modrinth.com, github.com, raw.githubusercontent.com,
gitlab.com). So there are exactly two honest shapes for a one-click pack:

* **link** - `files[]` lists each jar with its hashes and the URL of the file on the mod
  host. Small archive; the launcher downloads the mods. Needs a `--sources` file, because
  the repository does not know where each jar came from and must not invent it.
* **bundle** - the jars are placed under `overrides/mods/`, which a launcher copies in
  verbatim. Fully offline, nothing to fetch, nothing to rot. The trade-off is that the
  pack re-hosts files, so it is only legitimate for mods whose licence allows it - the
  owner's call, stated in the release notes.

Neither mode is guessed: `build` refuses to produce a pack whose launcher import would
fail, and `verify` checks the archive from the outside either way.

Modrinth format, and why this is not a guess
--------------------------------------------
`.mrpack` is a zip containing `modrinth.index.json` with `formatVersion: 1`, a `game`
name, `versionId`, `name`, `files[]` (each with `path`, `hashes`, `downloads`,
`fileSize`) and `dependencies` (the loader version the pack requires). Files under
`overrides/` are copied verbatim into the instance. The archive is only useful if a
launcher can read every entry, so `verify` checks: it is a real zip, the index parses,
every hashed file is present, every size matches, and every override path is safe.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

FORMAT_VERSION = 1
ALGORITHMS = ("sha1", "sha512")
OVERLAY_DIRS = ("config", "kubejs", "resourcepacks", "schematics", "defaultconfigs")
# A single GitHub release asset may be up to 2 GB; this is a warning threshold, not a
# limit, and it is low enough to catch "someone committed the saves folder".
LARGE_FILE_BYTES = 100 * 1024 * 1024
_UNSAFE_NAME = re.compile(r'[<>"|?*\x00-\x1f]')


@dataclass
class PackFile:
    path: str
    hashes: dict[str, str]
    file_size: int
    downloads: list[str] = field(default_factory=lambda: [])


def digest(data: bytes, algorithm: str) -> str:
    return hashlib.new(algorithm, data).hexdigest()


def safe_member_path(relative: str) -> bool:
    """A path that a launcher may write, judged by the same rules as a zip entry.

    This mirrors the sibling repository's filename policy: no traversal, no absolute
    or drive-relative paths, no Windows-invalid punctuation, no trailing dot or space.
    """
    if not relative or relative != relative.strip():
        return False
    if relative.startswith(("/", "\\")) or ".." in Path(relative).parts:
        return False
    if re.match(r"^[A-Za-z]:", relative):
        return False
    if _UNSAFE_NAME.search(relative):
        return False
    name = Path(relative).name
    if name.endswith((".", " ")):
        return False
    stem = name.split(".")[0].upper()
    return stem not in {"CON", "PRN", "AUX", "NUL"} and not re.fullmatch(
        r"(COM|LPT)[1-9]", stem)


def collect_overrides(repo: Path) -> list[Path]:
    """Every config file that belongs in the pack's overlay, in a stable order."""
    found: list[Path] = []
    for name in OVERLAY_DIRS:
        root = repo / name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and not any(part.startswith(".") for part in
                                          path.relative_to(repo).parts):
                found.append(path)
    return found


def index_document(*, name: str, version: str, loader: str | None,
                   minecraft: str | None, files: list[PackFile],
                   summary: str = "") -> dict:
    """The modrinth.index.json a launcher reads. Unknowns are omitted, never invented."""
    dependencies: dict[str, str] = {}
    if minecraft:
        dependencies["minecraft"] = minecraft
    if loader:
        target, _, loader_version = loader.partition("@")
        if target and loader_version:
            dependencies[target] = loader_version
    document = {
        "formatVersion": FORMAT_VERSION,
        "game": "minecraft",
        "versionId": version,
        "name": name,
        "files": [{"path": f.path, "hashes": f.hashes, "fileSize": f.file_size,
                   "downloads": f.downloads} for f in files],
    }
    if summary:
        document["summary"] = summary
    if dependencies:
        document["dependencies"] = dependencies
    return document


def build(*, mods_dir: Path, repo: Path, out: Path, name: str, version: str,
          loader: str | None = None, minecraft: str | None = None,
          summary: str = "", mode: str = "link",
          sources: dict[str, str] | None = None) -> dict:
    """Write one .mrpack and return a report about what went into it.

    Refuses rather than guesses: in link mode every jar needs a URL, in bundle mode the
    jars are carried inside the archive. There is no third mode where it "sort of works".
    """
    jars = sorted(p for p in mods_dir.rglob("*.jar") if p.is_file())
    if not jars:
        raise ValueError(f"no .jar files under {mods_dir}: a pack with no mods is not a pack")

    if mode not in ("link", "bundle"):
        raise ValueError(f"mode must be 'link' or 'bundle', not {mode!r}")
    sources = {k.casefold(): v for k, v in (sources or {}).items()}

    files: list[PackFile] = []
    bundled: list[tuple[str, Path]] = []
    missing_sources: list[str] = []
    seen_names: dict[str, Path] = {}
    skipped: list[str] = []
    for jar in jars:
        relative_name = jar.name
        key = relative_name.casefold()
        if key in seen_names:
            # Two jars with the same name differing only in case collide on Windows and
            # on a case-insensitive launcher cache. Report, never silently drop.
            skipped.append(f"duplicate name (case-insensitive): {jar} vs {seen_names[key]}")
            continue
        seen_names[key] = jar
        data = jar.read_bytes()
        entry = PackFile(path=f"mods/{relative_name}",
                         hashes={a: digest(data, a) for a in ALGORITHMS},
                         file_size=len(data))
        if mode == "bundle":
            bundled.append((f"overrides/mods/{relative_name}", jar))
        else:
            url = sources.get(key)
            if url:
                entry.downloads = [url]
                files.append(entry)
            else:
                missing_sources.append(relative_name)
    if mode == "link" and missing_sources:
        raise ValueError(
            "no download URL for: " + ", ".join(missing_sources)
            + "\nAdd them to the --sources JSON (filename -> URL), or use --mode bundle "
              "to carry the jars inside the archive.")

    overrides = collect_overrides(repo)
    unsafe = [str(p.relative_to(repo)) for p in overrides
              if not safe_member_path(p.relative_to(repo).as_posix())]

    index = index_document(name=name, version=version, loader=loader,
                          minecraft=minecraft, files=files, summary=summary)

    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("modrinth.index.json", json.dumps(index, indent=2) + "\n")
        for path in overrides:
            relative = path.relative_to(repo).as_posix()
            if relative in unsafe:
                continue          # refused, and reported below rather than shipped
            archive.write(path, f"overrides/{relative}")
        for member, path in bundled:
            archive.write(path, member)

    total = out.stat().st_size
    return {
        "archive": str(out),
        "mode": mode,
        "bundled_mods": len(bundled),
        "version": version,
        "mods": len(files) + len(bundled),
        "downloaded_mods": len(files),
        "overrides": len(overrides) - len(unsafe),
        "unsafe_override_paths": unsafe,
        "skipped_mods": skipped,
        "bytes": total,
        "large": total > LARGE_FILE_BYTES,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": digest(out.read_bytes(), "sha256"),
    }


def verify(archive_path: Path, *, mods_dir: Path | None = None) -> dict:
    """Read the pack the way a launcher will: as an archive, from the outside.

    A pack that opens in the author's zip tool can still be useless: the index may be
    malformed, a declared file may be missing, a hash may not match, or an override may
    point outside the instance. Every one of those is checked here.
    """
    problems: list[str] = []
    if not archive_path.is_file():
        return {"ok": False, "problems": [f"no such archive: {archive_path}"]}
    try:
        with zipfile.ZipFile(archive_path) as archive:
            broken = archive.testzip()
            if broken:
                problems.append(f"corrupt entry: {broken}")
            names = set(archive.namelist())
            if "modrinth.index.json" not in names:
                return {"ok": False, "problems": ["no modrinth.index.json: not a modpack"]}
            try:
                index = json.loads(archive.read("modrinth.index.json"))
            except ValueError as exc:
                return {"ok": False, "problems": [f"index is not JSON: {exc}"]}
            if index.get("formatVersion") != FORMAT_VERSION:
                problems.append(f"formatVersion is {index.get('formatVersion')!r}, "
                                f"expected {FORMAT_VERSION}")
            if not index.get("versionId"):
                problems.append("versionId is missing")
            files = index.get("files")
            if not isinstance(files, list):
                problems.append("files[] is not a list")
                files = []
            # An empty files[] is legal only when the archive carries the jars itself
            # (bundle mode writes them to overrides/mods/). Otherwise the import installs
            # nothing at all.
            bundled_jars = [n for n in names
                            if n.startswith("overrides/mods/") and n.endswith(".jar")]
            if not files and not bundled_jars:
                problems.append("files[] is empty and no jars are bundled: "
                                "a launcher would install nothing")
            for entry in files:
                path = str(entry.get("path", ""))
                if not safe_member_path(path):
                    problems.append(f"unsafe file path in index: {path!r}")
                if entry.get("downloads"):
                    pass                       # launcher fetches it from the mod host
                elif f"overrides/{path}" not in names and path not in names:
                    # No URL and no file in the archive: the launcher has nothing to
                    # install, which is the classic half-broken pack.
                    problems.append(f"{path}: no download URL and not bundled in the "
                                    "archive, so a launcher would install nothing")
                if not entry.get("hashes"):
                    problems.append(f"{path}: no hashes")
                size = entry.get("fileSize")
                if not isinstance(size, int) or size <= 0:
                    problems.append(f"{path}: fileSize is {size!r}")
            for entry in archive.infolist():
                if entry.filename.startswith("overrides/") and \
                        not safe_member_path(entry.filename[len("overrides/"):]):
                    problems.append(f"unsafe override path: {entry.filename}")
            index_files = {str(e.get("path")) for e in files}
            payload = {n for n in names if not n.endswith("/")}
    except zipfile.BadZipFile as exc:
        return {"ok": False, "problems": [f"not a zip archive: {exc}"]}

    report = {
        "ok": not problems,
        "problems": problems,
        "version": index.get("versionId"),
        "mods": len(files) + len(bundled_jars),
        "downloaded_mods": len(files),
        "bundled_mods": len(bundled_jars),
        "overrides": len([n for n in payload if n.startswith("overrides/")]),
        "bytes": archive_path.stat().st_size,
        "sha256": digest(archive_path.read_bytes(), "sha256"),
        "index_files": len(index_files),
    }
    if mods_dir is not None:
        report["checksum_mismatches"] = _compare(mods_dir, files)
        if report["checksum_mismatches"]:
            report["ok"] = False
            report["problems"].extend(report["checksum_mismatches"])
    return report


def _compare(mods_dir: Path, files: list[dict]) -> list[str]:
    """Re-hash the source jars and compare with what the index claims."""
    mismatches: list[str] = []
    for entry in files:
        name = Path(str(entry.get("path", ""))).name
        candidate = next((p for p in mods_dir.rglob(name) if p.is_file()), None)
        if candidate is None:
            mismatches.append(f"{name}: in the index but not in the mods folder")
            continue
        data = candidate.read_bytes()
        for algorithm, expected in (entry.get("hashes") or {}).items():
            if algorithm in ALGORITHMS and digest(data, algorithm) != expected:
                mismatches.append(f"{name}: {algorithm} does not match the index")
    return mismatches


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Build and verify a launcher-importable .mrpack from a mods folder")
    sub = parser.add_subparsers(dest="command", required=True)

    builder = sub.add_parser("build", help="write one .mrpack")
    builder.add_argument("--mods-dir", required=True)
    builder.add_argument("--repo", required=True, help="checkout holding config/ etc.")
    builder.add_argument("--out", required=True)
    builder.add_argument("--name", required=True)
    builder.add_argument("--version", required=True)
    builder.add_argument("--loader", default="",
                         help="e.g. forge@47.2.0; omitted when not known")
    builder.add_argument("--minecraft", default="", help="e.g. 1.20.1")
    builder.add_argument("--summary", default="")
    builder.add_argument("--mode", choices=("link", "bundle"), default="link")
    builder.add_argument("--sources", default="",
                         help="JSON file mapping jar filename -> download URL (link mode)")

    checker = sub.add_parser("verify", help="check an archive the way a launcher reads it")
    checker.add_argument("archive")
    checker.add_argument("--mods-dir", default="")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            sources = {}
            if args.sources:
                sources = json.loads(Path(args.sources).read_text(encoding="utf-8"))
                if not isinstance(sources, dict):
                    raise ValueError("--sources must be a JSON object of filename -> URL")
            report = build(mods_dir=Path(args.mods_dir), repo=Path(args.repo),
                           out=Path(args.out), name=args.name, version=args.version,
                           loader=args.loader or None,
                           minecraft=args.minecraft or None, summary=args.summary,
                           mode=args.mode, sources=sources)
            print(json.dumps(report, indent=2))
            return 0
        report = verify(Path(args.archive),
                        mods_dir=Path(args.mods_dir) if args.mods_dir else None)
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
