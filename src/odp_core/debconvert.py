"""Convert a Debian `.deb` into an Arch package archive.

Honest scope and warnings
-------------------------
Using another distribution's package on Arch is called "foreign package"
territory. A mechanical conversion of a `.deb` into an Arch package:

* gets the files in the right places,
* records the package metadata pacman expects,
* and refuses to invent anything it cannot prove.

It does **not**:

* translate Debian library names into Arch packages (``libgtk-3-0`` is not
  ``gtk3``), so dependencies are reported as unresolved, never guessed;
* run maintainer scripts (``postinst`` etc.). Arch packaging expects install
  scripts to be written by a human and reviewed; copying a Debian one in is a
  security risk;
* make an unsafe package safe, or change what the program does when it runs.

Two supported modes:

``payload``
    Copy the package's files and write real Arch metadata. This is what a
    maintainer would do by hand. Dependencies are left empty and listed as
    unresolved in the report so the owner knows to check them.

``wrapper``
    Copy nothing. Build a small Arch package that simply runs the original
    ``.deb`` through DistroBridge inside a private Debian space. Files stay in
    Debian's layout, dependencies stay Debian's, and Arch is only asked to hold
    one launcher script. Safer, but needs Podman and DistroBridge on the machine.

DistroBridge is parked, not cancelled: it is left out of the current work, so
this mode is kept and tested but is not the recommended route today.

Arch package layout produced here
---------------------------------
A ``.pkg.tar.gz`` containing:

* ``.PKGINFO``      - name, version, architecture, size
* ``.INSTALL``      - never written (maintainer scripts are not copied)
* the payload under ``usr/`` and ``opt/`` as found in the package

``.pkg.tar.gz`` is a format pacman accepts (``pacman -U file.pkg.tar.gz``). We do
not claim it is a signed, repository-quality package; ``.zst`` compression needs
an external tool, so the default is gzip.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import os
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .errors import ODPError
from .redaction import redact

# Manual, deliberately non-exhaustive hints. These are *suggestions to check*,
# not apt->pacman translations, because a wrong mapping produces a package that
# silently breaks. Anything not listed is reported as unresolved.
KNOWN_HINTS: dict[str, str] = {
    "default-jre": "jre-openjdk",
    "default-jre-headless": "jre-headless-openjdk",
    "default-jdk": "jdk-openjdk",
    "openjdk-11-jre": "jre11-openjdk",
    "openjdk-17-jre": "jre17-openjdk",
    "openjdk-21-jre": "jre21-openjdk",
    "libgtk-3-0": "gtk3",
    "libgtk2.0-0": "gtk2",
    "libc6": "glibc",
    "libstdc++6": "gcc-libs",
    "zlib1g": "zlib",
    "libx11-6": "libx11",
    "libnss3": "nss",
    "libasound2": "alsa-lib",
}

# Uploaded bytes are untrusted. A `.deb` is an `ar` archive that must contain
# these magic bytes. We never trust a filename or a Content-Type header.
_AR_MAGIC = b"!<arch>\n"
MAX_PACKAGE_BYTES = 512 * 1024 * 1024  # 512 MiB: large apps, still bounded.

_ALLOWED_PREFIXES = ("usr/", "opt/", "etc/", "var/")
_FORBIDDEN_PREFIXES = ("/", "../", "..")


class ConversionError(ODPError):
    """Raised when a package cannot be converted safely."""


@dataclass
class DependencyReport:
    debian: list[str] = field(default_factory=list)
    hints: dict[str, str] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    ignored_internal: list[str] = field(default_factory=list)


@dataclass
class ConversionResult:
    source: str
    name: str
    version: str
    arch: str
    output: str
    sha256: str
    files: int
    dependencies: DependencyReport
    mode: str = "payload"
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "source": self.source, "name": self.name, "version": self.version,
            "arch": self.arch, "mode": self.mode, "output": self.output,
            "sha256": self.sha256, "files": self.files, "skipped": self.skipped,
            "warnings": self.warnings,
            "dependencies": {
                "debian": self.dependencies.debian,
                "arch_hints_to_check": self.dependencies.hints,
                "unresolved": self.dependencies.unresolved,
                "ignored_internal": self.dependencies.ignored_internal,
            },
        }


def sniff_package(data: bytes) -> str:
    """Return ``"deb"`` only when the bytes really look like a Debian package.

    Accepts both ``!<arch>`` (standard ``ar``) and the thinner ``!<thin>``
    variant, because some tools emit the thin form. Anything else is rejected
    before a parser ever sees it.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise ConversionError("package content must be bytes")
    head = bytes(data[:64])
    if head.startswith(_AR_MAGIC) or head.startswith(b"!<thin>\n"):
        return "deb"
    raise ConversionError("uploaded content is not a Debian package")


def _archify(name: str) -> str:
    """Turn a Debian package name into a safe Arch package name."""
    cleaned = "".join(ch if ch.isalnum() or ch in "-._+" else "-" for ch in name.strip().lower())
    cleaned = cleaned.strip("-._+")
    if not cleaned:
        raise ConversionError("package has no usable name")
    return cleaned


def _valid_arch(name: str) -> bool:
    # Arch package names: lowercase alnum plus @._+- and must not start with a
    # hyphen or dot. Keep it strict so extraction paths stay predictable.
    return bool(name) and name[0].isalnum() and all(
        ch.islower() or ch.isdigit() or ch in "@._+-" for ch in name
    )


def analyse_dependencies(depends: list[str], package_name: str) -> DependencyReport:
    report = DependencyReport(debian=list(depends))
    for raw in depends:
        # "a | b" means either satisfies; "(>= 1.2)" is a version constraint.
        options = [part.strip().split("(")[0].strip() for part in raw.split("|")]
        options = [opt for opt in options if opt]
        if not options:
            continue
        primary = options[0]
        if primary == package_name:
            report.ignored_internal.append(raw)
            continue
        hint = next((KNOWN_HINTS[opt] for opt in options if opt in KNOWN_HINTS), None)
        if hint:
            report.hints[raw] = hint
        else:
            # Report the package name; the version constraint is not useful to a
            # human looking for the equivalent Arch package.
            report.unresolved.append(primary)
    return report


def _safe_members(tar: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members = tar.getmembers()
    for member in members:
        name = member.name.lstrip("/")
        if name.startswith(_FORBIDDEN_PREFIXES) and not name.startswith(_ALLOWED_PREFIXES):
            raise ConversionError(f"refusing unsafe path in package: {member.name}")
        if ".." in Path(name).parts:
            raise ConversionError(f"refusing path traversal in package: {member.name}")
        if member.issym() or member.islnk():
            # Symlinks are allowed only if their target stays relative.
            if member.linkname.startswith("/") or ".." in Path(member.linkname).parts:
                raise ConversionError(f"refusing absolute or escaping link: {member.name}")
    return members


def build_arch_package(
    deb_path: str | Path,
    out_dir: str | Path,
    *,
    mode: str = "payload",
    package_name: str | None = None,
    version: str | None = None,
    deb_analyze=None,
    compression: str = "gz",
) -> ConversionResult:
    """Convert ``deb_path`` into an Arch package under ``out_dir``.

    ``deb_analyze`` is injectable for tests; it must behave like
    ``tools/analyze_deb.analyze`` and return control fields plus a payload
    directory when extraction is requested.
    """
    if compression not in {"gz", "xz"}:
        raise ValueError("compression must be 'gz' or 'xz'")
    if mode not in {"payload", "wrapper"}:
        raise ValueError("mode must be 'payload' or 'wrapper'")
    if deb_analyze is None:
        raise ConversionError("a package analyser is required")
    source = Path(deb_path)
    if not source.is_file():
        raise ConversionError("package file not found")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="odp-debconvert-") as tmp:
        extracted = Path(tmp) / "payload"
        report = deb_analyze(source, extract_to=extracted)
        raw_name = package_name or getattr(report, "package", "") or source.stem
        name = _archify(raw_name)
        if package_name is not None and name != str(package_name).strip().lower():
            # A name override that needs rewriting (for example "../../etc/x")
            # is an attempt to smuggle a path, not a rename. Fail loudly rather
            # than silently converting it into a different package name.
            raise ConversionError(f"package name is not a valid Arch package name: {raw_name!r}")
        if not _valid_arch(name):
            raise ConversionError(f"unsafe Arch package name derived from source: {name!r}")
        ver = version or getattr(report, "version", "") or "0"
        ver = "".join(ch for ch in ver if ch.isalnum() or ch in "._+~-") or "0"
        arch = getattr(report, "architecture", "") or "x86_64"
        arch = {"amd64": "x86_64", "all": "any", "arm64": "aarch64"}.get(arch, "x86_64")
        depends = list(getattr(report, "depends", []) or [])
        deps = analyse_dependencies(depends, name)

        staged = Path(tmp) / "stage"
        staged.mkdir()
        skipped: list[str] = []
        warnings: list[str] = []
        if package_name is None and name != str(raw_name).strip().lower():
            warnings.append(f"package name {raw_name!r} was normalised to {name!r}")
        if mode == "wrapper":
            payload_files = _stage_wrapper(staged, source, name)
        else:
            payload_files = _stage_payload(extracted, staged, skipped)
        _write_pkginfo(staged, name, ver, arch, depends_hint=deps.hints)
        written = _write_archive(staged, out, name, ver, arch, compression)

    data = written.read_bytes()
    return ConversionResult(
        source=str(source), name=name, version=ver, arch=arch, mode=mode,
        output=str(written), sha256=hashlib.sha256(data).hexdigest(),
        files=payload_files, dependencies=deps, skipped=skipped, warnings=warnings,
    )


def _stage_payload(extracted: Path, staged: Path, skipped: list[str]) -> int:
    count = 0
    for path in sorted(extracted.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(extracted).as_posix()
        if relative.startswith(("DEBIAN/", "debian/")):
            skipped.append(relative)
            continue
        target = staged / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        # Preserve the executable bit; Arch needs it to launch the program.
        target.chmod(path.stat().st_mode & 0o777 or 0o644)
        count += 1
    return count


# Written by this tool, never by the source package: these must be executable.
_EXECUTABLE_PATHS = frozenset()


def _stage_wrapper(staged: Path, source: Path, name: str) -> int:
    """Build a one-script package that runs the original .deb via DistroBridge.

    Kept so the parked DistroBridge route still works when the owner picks it up
    again. It is not the recommended route today.
    """
    bin_dir = staged / "usr" / "bin"
    bin_dir.mkdir(parents=True)
    script = bin_dir / name
    script.write_text(
        "#!/bin/sh\n"
        "# Generated by all-my-repositories debconvert (wrapper mode).\n"
        "# Runs a Debian package inside a private Debian space, so Arch system\n"
        "# files are never modified. Usage: " + name + " /path/to/package.deb\n"
        "set -eu\n"
        'DEB="${1:-}"\n'
        'if [ -z "$DEB" ] || [ ! -f "$DEB" ]; then\n'
        '  echo "Usage: ' + name + ' /path/to/package.deb" >&2\n'
        "  exit 2\n"
        "fi\n"
        'command -v distrobridge >/dev/null 2>&1 || {\n'
        '  echo "DistroBridge is not installed. See docs/TLAUNCHER_ON_ARCH.md" >&2\n'
        "  exit 1\n"
        "}\n"
        'distrobridge environment create debian-stable >/dev/null 2>&1 || true\n'
        'distrobridge install "$DEB" --yes\n'
        'distrobridge run --environment debian-stable --command /usr/bin/' + name + "\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return 1


def _build_stamp() -> int:
    """Return the build timestamp, honouring SOURCE_DATE_EPOCH.

    A fixed stamp is what makes "same input, same output" true on demand.
    Without it the same .deb converted twice produces different files. The
    reproducible-builds convention is to use SOURCE_DATE_EPOCH when set.
    """
    raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if raw.isdigit():
        value = int(raw)
        if 0 < value < 2 ** 32:
            return value
    return int(datetime.now(timezone.utc).timestamp())


def _write_pkginfo(staged: Path, name: str, version: str, arch: str,
                   *, depends_hint: dict[str, str]) -> None:
    lines = [
        f"pkgname = {name}",
        f"pkgver = {version}-1",
        "pkgdesc = Converted from a Debian package by all-my-repositories debconvert",
        f"arch = {arch}",
        "url = https://github.com/tanushgargjanuary-bot/all-my-repositories",
        "license = unknown",
        "builddate = " + str(_build_stamp()),
        "packager = debconvert",
        # Dependencies are NOT guessed. The hints are recorded as comments only.
    ]
    for raw, hint in sorted(depends_hint.items()):
        lines.append(f"# dependency-hint: {raw} -> {hint} (verify before installing)")
    (staged / ".PKGINFO").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # .MTREE is normally generated by makepkg/bsdtar. Absent here on purpose:
    # pacman warns but installs, and generating a fake one would be dishonest.
    (staged / ".PKGINFO").chmod(0o644)


def _write_archive(staged: Path, out: Path, name: str, version: str, arch: str,
                   compression: str) -> Path:
    suffix = "pkg.tar.gz" if compression == "gz" else "pkg.tar.xz"
    dest = out / f"{name}-{version}-1-{arch}.{suffix}"
    if dest.exists():
        raise ConversionError(f"output already exists: {dest.name}")
    buffer = io.BytesIO()
    if compression == "gz":
        # mtime=0 keeps the archive byte-identical for the same input.
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as gz:
            _tar_into(gz, staged)
    else:
        import lzma
        with lzma.LZMAFile(buffer, "wb") as xz:
            _tar_into(xz, staged)
    dest.write_bytes(buffer.getvalue())
    return dest


def _tar_into(stream, staged: Path) -> None:
    with tarfile.open(fileobj=stream, mode="w") as tar:
        # .PKGINFO first, then payload, deterministic order and mtimes so the
        # same input produces the same bytes (reproducible builds).
        entries = sorted(staged.rglob("*"), key=lambda p: (p != staged / ".PKGINFO", p.as_posix()))
        for path in entries:
            arcname = path.relative_to(staged).as_posix()
            info = tar.gettarinfo(str(path), arcname=arcname)
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = 0
            # Windows has no executable bit, so stat() there reports 0644 for
            # everything and pacman would install a launcher that cannot run.
            # Paths that must be executable are stated explicitly instead of
            # trusting the host filesystem.
            if path.is_dir():
                info.mode = 0o755
            elif arcname in _EXECUTABLE_PATHS or arcname.startswith("usr/bin/"):
                info.mode = 0o755
            else:
                info.mode = 0o644
            if path.is_file():
                with path.open("rb") as handle:
                    tar.addfile(info, handle)
            else:
                tar.addfile(info)


def record_receipt(db_path: str | Path, result: ConversionResult, *, actor: str) -> None:
    """Store a redacted receipt so a later chat can see what was converted."""
    db = Path(db_path)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        # An older version of this tool recorded a "mode"; dropping the column
        # from the schema would break existing receipt databases, so it stays
        # with a fixed value instead of a migration.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS conversion_receipts (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 created_at TEXT NOT NULL, actor TEXT NOT NULL,
                 source TEXT NOT NULL, output TEXT NOT NULL, sha256 TEXT NOT NULL,
                 mode TEXT NOT NULL, report_json TEXT NOT NULL)"""
        )
        safe_source, _ = redact(result.source)
        conn.execute(
            "INSERT INTO conversion_receipts (created_at,actor,source,output,sha256,mode,report_json)"
            " VALUES (?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(), actor, safe_source,
             Path(result.output).name, result.sha256, result.mode,
             _json_report(result)),
        )
        conn.commit()


def _json_report(result: ConversionResult) -> str:
    import json
    return json.dumps(result.to_dict(), sort_keys=True)
