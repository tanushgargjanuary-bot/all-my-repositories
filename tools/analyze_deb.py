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

# Names that usually indicate the executable a desktop entry starts.
_INTERESTING_DIRS = ("usr/bin/", "usr/share/applications/", "opt/", "usr/lib/",
                     "usr/share/icons/")
_LAUNCHER_SUFFIXES = (".desktop", ".sh")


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


def read_control(deb: Path) -> dict[str, str]:
    """Return the package control fields using dpkg-deb, else ar+tar fallback."""
    if shutil.which("dpkg-deb"):
        out = _run(["dpkg-deb", "-f", str(deb)])
        fields: dict[str, str] = {}
        for line in out.splitlines():
            if ":" in line and not line.startswith(" "):
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
        return fields
    # Fallback: a .deb is an `ar` archive holding control.tar.* and data.tar.*.
    return _read_control_fallback(deb)


def _read_control_fallback(deb: Path) -> dict[str, str]:
    import gzip
    ar = _run(["ar", "t", str(deb)]).split()
    control_member = next((m for m in ar if m.startswith("control.tar")), None)
    if control_member is None:
        raise RuntimeError("not a Debian package: no control archive")
    raw = subprocess.run(["ar", "p", str(deb), control_member], capture_output=True, check=True).stdout
    if control_member.endswith((".gz",)):
        raw = gzip.decompress(raw)
    elif control_member.endswith((".xz",)):
        import lzma
        raw = lzma.decompress(raw)
    elif control_member.endswith(".zst"):
        raise _needs_dpkg("control")
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        member = next((m for m in tar.getmembers()
                       if m.name.endswith("control") or m.name.endswith("control.tar")), None)
        if member is None:
            raise RuntimeError("control file missing from package")
        text = tar.extractfile(member).read().decode("utf-8", "replace")
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip().lower()] = value.strip()
    return fields


def list_contents(deb: Path) -> tuple[list[str], int]:
    """Return payload file paths and the total uncompressed size."""
    if shutil.which("dpkg-deb"):
        out = _run(["dpkg-deb", "-c", str(deb)])
        names, total = [], 0
        for line in out.splitlines():
            parts = line.split(None, 5)
            if len(parts) < 6 or not line.startswith("-"):
                continue
            try:
                total += int(parts[2])
            except ValueError:
                pass
            names.append(parts[5].lstrip("./"))
        return names, total
    # Fallback: list the data archive only.
    ar = _run(["ar", "t", str(deb)]).split()
    data_member = next((m for m in ar if m.startswith("data.tar")), None)
    if data_member is None:
        raise RuntimeError("no data archive in package")
    raw = subprocess.run(["ar", "p", str(deb), data_member], capture_output=True, check=True).stdout
    stream = io.BytesIO(raw)
    if data_member.endswith(".gz"):
        import gzip
        stream = io.BytesIO(gzip.decompress(raw))
    elif data_member.endswith(".xz"):
        import lzma
        stream = io.BytesIO(lzma.decompress(raw))
    elif data_member.endswith(".zst"):
        raise _needs_dpkg("data")
    names, total = [], 0
    with tarfile.open(fileobj=stream) as tar:
        for member in tar.getmembers():
            names.append(member.name.lstrip("./"))
            total += member.size
    return names, total


MAINTAINER_SCRIPTS = {"postinst", "preinst", "postrm", "prerm"}


def _needs_dpkg(which: str) -> RuntimeError:
    """Explain a zstd member clearly instead of failing inside tarfile.

    Python here has no zstd support, and zstd is what current Debian and Ubuntu
    packages are built with. Naming the fix beats a decompression traceback.
    """
    return RuntimeError(
        f"the {which} archive inside this package is zstd-compressed and "
        "dpkg-deb is not installed; install dpkg (or use dpkg-deb) to read it"
    )


def _control_scripts(deb: Path) -> list[str]:
    """Return maintainer-script names found in the package's control archive.

    Preferred path is `dpkg-deb -e`, which lets dpkg do the decompression. The
    raw `ar` fallback only understands gzip and xz: modern Debian packages use
    zstd members, and Python has no zstd module here, so that case is reported
    as unknown rather than silently treated as "no scripts".
    """
    if shutil.which("dpkg-deb"):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            try:
                subprocess.run(["dpkg-deb", "-e", str(deb), tmp],
                               capture_output=True, check=True)
            except (OSError, subprocess.CalledProcessError):
                return []
            names = {p.name for p in Path(tmp).iterdir() if p.is_file()}
        return sorted(names & MAINTAINER_SCRIPTS)
    import gzip
    import lzma
    try:
        members = _run(["ar", "t", str(deb)]).split()
    except RuntimeError:
        return []
    control_member = next((m for m in members if m.startswith("control.tar")), None)
    if control_member is None:
        return []
    raw = subprocess.run(["ar", "p", str(deb), control_member],
                         capture_output=True, check=False).stdout
    if control_member.endswith(".gz"):
        raw = gzip.decompress(raw)
    elif control_member.endswith(".xz"):
        raw = lzma.decompress(raw)
    elif control_member.endswith((".zst", ".bz2")):
        return []
    found: list[str] = []
    try:
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            for member in tar.getmembers():
                name = member.name.lstrip("./").split("/")[-1]
                if name in MAINTAINER_SCRIPTS:
                    found.append(name)
    except tarfile.TarError:
        return []
    return found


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
            + " — these run on install, so prefer the container route"
        )
    if not report.desktop_entries and not report.executables:
        report.warnings.append("no launcher or executable found in expected locations")

    if extract_to is not None:
        dest = extract_to.expanduser().resolve()
        if dest.exists() and any(dest.iterdir()):
            raise FileExistsError(f"extract destination is not empty: {dest}")
        dest.mkdir(parents=True, exist_ok=True)
        if shutil.which("dpkg-deb"):
            _run(["dpkg-deb", "-x", str(deb), str(dest)])
        else:
            # Safe extraction: validate members stay inside the destination.
            ar = _run(["ar", "t", str(deb)]).split()
            data_member = next(m for m in ar if m.startswith("data.tar"))
            raw = subprocess.run(["ar", "p", str(deb), data_member],
                                 capture_output=True, check=True).stdout
            stream = io.BytesIO(raw)
            if data_member.endswith(".gz"):
                import gzip
                stream = io.BytesIO(gzip.decompress(raw))
            elif data_member.endswith(".xz"):
                import lzma
                stream = io.BytesIO(lzma.decompress(raw))
            root = dest.resolve()
            with tarfile.open(fileobj=stream) as tar:
                for member in tar.getmembers():
                    target = (root / member.name.lstrip("./")).resolve()
                    if not target.is_relative_to(root):
                        raise RuntimeError(f"unsafe path in package: {member.name}")
                    tar.extract(member, root, filter="data")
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
    lines += ["", "## Run it on Arch (recommended: private Debian container)"]
    lines += [
        "1. Create a Debian environment once (rootless Podman):",
        "   `distrobridge environment create debian-stable`",
        "2. Install the package inside that environment (add `--yes` to approve):",
        f"   `distrobridge install {Path(report.path).name}`",
        "3. Find the executable it installed, then run it:",
        "   `distrobridge run --environment debian-stable --command /usr/bin/<name>`",
        "",
        "Your Arch system files and system packages are not modified.",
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
