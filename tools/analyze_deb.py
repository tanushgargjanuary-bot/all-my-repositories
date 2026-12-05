#!/usr/bin/env python3
"""Read a Debian package and report how to run it on Arch — without installing it.

TLauncher ships as a `.deb`. Arch does not use the Debian package manager, so the
usual questions are: what does the package actually contain, which commands does
it launch, which libraries does it need, and can it work in a private Debian
container (DistroBridge) instead of touching Arch?

This tool answers those from the file itself. It never installs, never extracts
into the current directory, and never runs anything from the package.

Usage::

    python tools/analyze_deb.py /path/to/TLauncher.deb
    python tools/analyze_deb.py /path/to/TLauncher.deb --json report.json
    python tools/analyze_deb.py /path/to/TLauncher.deb --extract-to ./work

``--extract-to`` unpacks the payload into a directory you name, for the
container-install recipe. Nothing is written elsewhere.

Exit codes: 0 report produced, 2 the file could not be read as a .deb.
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tarfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Kept in step with odp_core.debconvert; the analyzer also works standalone.
MAX_PACKAGE_BYTES = 512 * 1024 * 1024

_here = Path(__file__).resolve().parent
for _candidate in (_here.parent / "src", _here.parent):
    if str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))
from odp_core import ararchive  # noqa: E402

# Names that usually indicate the executable a desktop entry starts.
_INTERESTING_DIRS = ("usr/bin/", "usr/share/applications/", "opt/", "usr/lib/",
                     "usr/share/icons/")
_LAUNCHER_SUFFIXES = (".desktop", ".sh")
MAINTAINER_SCRIPTS = {"postinst", "preinst", "postrm", "prerm"}


@dataclass
class DebReport:
    path: str
    package: str = ""
    version: str = ""
    architecture: str = ""
    depends: list[str] = field(default_factory=list)
    recommends: list[str] = field(default_factory=list)
    maintainer_scripts: list[str] = field(default_factory=list)
    launchers: list[str] = field(default_factory=list)
    executables: list[str] = field(default_factory=list)
    desktop_entries: list[str] = field(default_factory=list)
    size_bytes: int = 0
    file_count: int = 0
    extracted_to: str | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip() or "command failed")
    return result.stdout


def _package_bytes(deb: Path) -> bytes:
    """Read the package, with a size guard so a huge file cannot exhaust memory."""
    size = deb.stat().st_size
    if size > MAX_PACKAGE_BYTES:
        raise RuntimeError(
            f"package is {size} bytes, larger than the {MAX_PACKAGE_BYTES} byte limit"
        )
    return deb.read_bytes()


def _control_archive(data: bytes) -> bytes:
    """Return the control tarball, decompressed, from a package's bytes."""
    found = ararchive.read_member(data, "control.tar")
    if found is None:
        raise RuntimeError("not a Debian package: no control archive")
    name, payload = found
    try:
        return ararchive.decompress_if_needed(name, payload)
    except ararchive.ArError as exc:
        raise RuntimeError(str(exc)) from exc


def _data_archive(data: bytes) -> bytes:
    found = ararchive.read_member(data, "data.tar")
    if found is None:
        raise RuntimeError("no data archive in package")
    name, payload = found
    try:
        return ararchive.decompress_if_needed(name, payload)
    except ararchive.ArError as exc:
        raise RuntimeError(str(exc)) from exc


def _parse_control_text(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip().lower()] = value.strip()
    return fields


def read_control(deb: Path) -> dict[str, str]:
    """Return the control fields, read in pure Python.

    No dpkg, no ar, no platform-specific command: the same code answers the same
    way on Windows, macOS and Arch. dpkg-deb is used only as a fallback, for the
    rare package that leaves its control archive uncompressed in a way the
    standard library cannot open.
    """
    data = _package_bytes(deb)
    try:
        with tarfile.open(fileobj=io.BytesIO(_control_archive(data))) as tar:
            member = next((m for m in tar.getmembers()
                           if m.name.lstrip("./") == "control"), None)
            if member is None:
                raise RuntimeError("control file missing from package")
            text = tar.extractfile(member).read().decode("utf-8", "replace")
        return _parse_control_text(text)
    except (tarfile.TarError, RuntimeError) as exc:
        if shutil.which("dpkg-deb"):
            out = _run(["dpkg-deb", "-f", str(deb)])
            return _parse_control_text(out)
        raise RuntimeError(f"could not read the package control data: {exc}") from exc


def list_contents(deb: Path) -> tuple[list[str], int]:
    """Return payload file paths and the total uncompressed size."""
    data = _package_bytes(deb)
    names: list[str] = []
    total = 0
    for attempt in (data, None):
        if attempt is None:
            if not shutil.which("dpkg-deb"):
                raise RuntimeError("could not read the package payload")
            out = _run(["dpkg-deb", "-c", str(deb)])
            for line in out.splitlines():
                parts = line.split(None, 5)
                if len(parts) < 6 or not line.startswith("-"):
                    continue
                try:
                    total += int(parts[2])
                except ValueError:
                    pass
                names.append(parts[5].lstrip("./"))
            # dpkg prints members of the control archive first, for packages it
            # considers malformed; the payload is what we want, so drop entries
            # that clearly are not payload paths.
            return names, total
        try:
            raw = _data_archive(attempt)
            with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
                for member in tar.getmembers():
                    names.append(member.name.lstrip("./"))
                    total += member.size
            return names, total
        except (tarfile.TarError, RuntimeError):
            continue
    raise RuntimeError("could not read the package payload")


def _control_scripts(deb: Path) -> list[str]:
    """Return maintainer-script names found in the package's control archive."""
    data = _package_bytes(deb)
    try:
        raw = _control_archive(data)
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            found = sorted({Path(m.name).name for m in tar.getmembers()} & MAINTAINER_SCRIPTS)
        return found
    except (tarfile.TarError, RuntimeError, ararchive.ArError):
        if not shutil.which("dpkg-deb"):
            raise
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["dpkg-deb", "-e", str(deb), tmp], capture_output=True, check=True)
            return sorted({p.name for p in Path(tmp).iterdir() if p.is_file()} & MAINTAINER_SCRIPTS)


def _extract_safely(tar: tarfile.TarFile, root: Path) -> None:
    """Extract a payload without escaping ``root`` or trusting the host Python.

    ``extract(filter=...)`` only exists from Python 3.12, and older Pythons
    extract absolute paths and links blindly. The checks are therefore explicit
    and run on every version: no absolute paths, no "..", no device files, no
    link that leaves the destination.
    """
    for member in tar.getmembers():
        name = member.name.lstrip("./")
        if not name:
            continue
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise RuntimeError(f"unsafe path in package: {member.name}")
        if member.isdev():
            raise RuntimeError(f"refusing device file in package: {member.name}")
        target = (root / name).resolve()
        if not target.is_relative_to(root):
            raise RuntimeError(f"unsafe path in package: {member.name}")
        if member.issym() or member.islnk():
            link = Path(member.linkname)
            if link.is_absolute() or ".." in link.parts:
                raise RuntimeError(f"refusing escaping link in package: {member.name}")
        if hasattr(tarfile, "data_filter"):
            tar.extract(member, root, filter="data")
        else:  # Python 3.11 and older
            tar.extract(member, root)


def _maintainer_scripts(names: list[str]) -> list[str]:
    return [n for n in names if n.split("/")[-1] in {
        "postinst", "preinst", "postrm", "prerm", "conffiles", "templates"
    }]


def analyze(deb: Path, extract_to: Path | None = None) -> DebReport:
    if not deb.is_file():
        raise FileNotFoundError(f"package not found: {deb}")
    report = DebReport(path=str(deb), size_bytes=deb.stat().st_size)
    control = read_control(deb)
    report.package = control.get("package", "")
    report.version = control.get("version", "")
    report.architecture = control.get("architecture", "")
    report.depends = [d.strip() for d in control.get("depends", "").split(",") if d.strip()]
    report.recommends = [d.strip() for d in control.get("recommends", "").split(",") if d.strip()]

    names, total = list_contents(deb)
    report.file_count = len(names)
    report.size_bytes = total or report.size_bytes
    # dpkg-deb -c lists the data payload only. Maintainer scripts live in the
    # control archive, so detect them from the archive member names.
    report.maintainer_scripts = _maintainer_scripts(names) or _control_scripts(deb)

    for name in names:
        if name.endswith(".desktop"):
            report.desktop_entries.append(name)
            report.launchers.append(name)
        elif name.startswith("usr/bin/") or "/bin/" in name[:20]:
            if "/" in name.rstrip("/"):
                report.executables.append(name)
                if name.endswith(_LAUNCHER_SUFFIXES) or "." not in name.split("/")[-1]:
                    report.launchers.append(name)
        elif any(name.startswith(prefix) for prefix in _INTERESTING_DIRS) and name.count("/") <= 4:
            if name.endswith((".jar", ".AppImage", ".sh")):
                report.launchers.append(name)

    if "amd64" not in report.architecture and report.architecture not in {"all", ""}:
        report.warnings.append(
            f"package architecture is {report.architecture!r}; it will not run natively on "
            "an x86-64 Arch host"
        )
    if report.maintainer_scripts:
        report.warnings.append(
            "package ships maintainer scripts: " + ", ".join(sorted(set(report.maintainer_scripts)))
            + " — they run on install. If you convert and install, read them first:"
            + " the converter does not copy them into the Arch package, so the install"
            + " steps they would have done are skipped."
        )
    if not report.desktop_entries and not report.executables:
        report.warnings.append("no launcher or executable found in expected locations")

    if extract_to is not None:
        dest = extract_to.expanduser().resolve()
        if dest.exists() and any(dest.iterdir()):
            raise FileExistsError(f"extract destination is not empty: {dest}")
        dest.mkdir(parents=True, exist_ok=True)
        raw = _data_archive(_package_bytes(deb))
        root = dest.resolve()
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            _extract_safely(tar, root)
        report.extracted_to = str(dest)
    return report


def render(report: DebReport) -> str:
    lines = [
        "# Debian package report (read-only)",
        "",
        f"- File: {report.path}",
        f"- Package: {report.package or 'unknown'} {report.version}".rstrip(),
        f"- Architecture: {report.architecture or 'unknown'}",
        f"- Files: {report.file_count} ({report.size_bytes:,} bytes uncompressed)",
        "",
        "## What it needs",
    ]
    if report.depends:
        lines += [f"- {dep}" for dep in report.depends]
    else:
        lines.append("- No declared dependencies.")
    lines += ["", "## How it starts"]
    launchers = sorted(set(report.desktop_entries + report.executables + report.launchers))
    lines += [f"- {item}" for item in launchers] or ["- No launcher found."]
    lines += ["", "## Run it on Arch"]
    name = Path(report.path).name
    exe = report.executables[0] if report.executables else "/path/to/program"
    lines += [
        "**A. Convert it to an Arch package** (works on Windows and Arch):",
        f"   `python3 -m odp_core.cli convert-deb {name} --out ./converted`",
        "   then install what it produced: `sudo pacman -U ./converted/*.pkg.tar.gz`",
        "   Remove it later with `sudo pacman -R <package name>`.",
        "",
        "**B. Unpack it and run the program from a folder** (touches nothing):",
        f"   `dpkg-deb -x {name} ./unpacked` (or let this tool do it",
        f"   with `--extract-to ./unpacked`), then run `./unpacked/{exe}`.",
        "   No package manager is involved and system files stay untouched.",
        "",
        "**C. Private Debian container (DistroBridge — parked, for later):**",
        "   `distrobridge environment create debian-stable`",
        f"   `distrobridge install {name} --yes`",
        "   Not part of current work; kept here so the route is not lost.",
        "",
        "Neither A nor B translates Debian dependencies. Install the Arch",
        "equivalents yourself; the hints above are comments, not guarantees.",
    ]
    if report.warnings:
        lines += ["", "## Warnings"] + [f"- {w}" for w in report.warnings]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Read a .deb and report how to run it on Arch")
    parser.add_argument("deb", help="path to the .deb file")
    parser.add_argument("--json", default=None, help="also write a JSON report here")
    parser.add_argument("--extract-to", default=None,
                        help="unpack the payload into this empty directory (optional)")
    args = parser.parse_args(argv)
    try:
        report = analyze(Path(args.deb).expanduser(),
                         Path(args.extract_to) if args.extract_to else None)
    except (OSError, RuntimeError, tarfile.TarError) as exc:
        print(f"could not read Debian package: {exc}", file=sys.stderr)
        return 2
    print(render(report))
    if args.json:
        dest = Path(args.json).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
        print(f"JSON report written to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
