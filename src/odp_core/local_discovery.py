"""Bounded, read-only local filesystem discovery.

The Python scanner in this module is the reference implementation and always
remains available. When the optional std-only Rust helper (`odp-scanner`,
see `crates/odp-scanner/` and `docs/RUST_PORT_PLAN.md`) is built, `scan()`
uses it as an accelerator for large trees and *validates* its output before
trusting it; any doubt — missing binary, bad output, entry-limit partials,
non-UTF-8 names — falls back to the Python scanner unchanged. The Rust
helper never widens the limits: the Python `__init__` validation above the
scan still runs first and is the only source of those bounds.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path


class LocalDiscoveryError(ValueError):
    """The requested scan root or limits are invalid."""


@dataclass(frozen=True, slots=True)
class FilesystemEntry:
    relative_path: str
    kind: str
    size_bytes: int | None
    modified_at_ns: int


@dataclass(frozen=True, slots=True)
class LocalDiscoveryResult:
    root: str
    entries: tuple[FilesystemEntry, ...]
    partial: bool
    warnings: tuple[str, ...]


class _RustScannerError(RuntimeError):
    """The Rust accelerator is unavailable or its output cannot be trusted."""


_ENTRY_LIMIT_WARNING = "entry limit reached; scan is incomplete"
_NON_UTF8_WARNING = "non-UTF8 entry names were skipped"
# Cases where the Rust helper's result may legitimately differ from the
# Python reference (which entry a limit cut falls on depends on traversal
# order; non-UTF-8 names cannot round-trip through the Rust wire format).
# In these cases the Python scanner re-runs and is authoritative.
_RUST_FALLBACK_WARNINGS = frozenset({_ENTRY_LIMIT_WARNING, _NON_UTF8_WARNING})


def _find_scanner_binary() -> Path | None:
    """Locate the optional Rust scanner without ever requiring it.

    Search order: `ODP_SCANNER_BIN` override, the in-repo release/debug
    build outputs, then `PATH`. `ODP_DISABLE_RUST_SCANNER=1` turns the
    accelerator off entirely (used by tests to exercise the Python path).
    """
    if os.environ.get("ODP_DISABLE_RUST_SCANNER") == "1":
        return None
    candidates: list[Path] = []
    override = os.environ.get("ODP_SCANNER_BIN", "").strip()
    if override:
        candidates.append(Path(override).expanduser())
    repo_root = Path(__file__).resolve().parent.parent.parent
    candidates.extend([
        repo_root / "crates" / "odp-scanner" / "target" / "release" / "odp-scanner",
        repo_root / "crates" / "odp-scanner" / "target" / "debug" / "odp-scanner",
        repo_root / "crates" / "odp-scanner" / "target" / "release" / "odp-scanner.exe",
        repo_root / "crates" / "odp-scanner" / "target" / "debug" / "odp-scanner.exe",
    ])
    on_path = shutil.which("odp-scanner")
    if on_path:
        candidates.append(Path(on_path))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def _parse_rust_output(text: str, *, max_entries: int) -> tuple[list[FilesystemEntry], bool, list[str]]:
    """Validate `odp-scanner` JSON-Lines output strictly.

    Pure function (no I/O) so the contract can be tested without a built
    binary. Any deviation raises `_RustScannerError`; the caller then falls
    back to the Python scanner instead of trusting partial data.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise _RustScannerError("scanner produced no output")
    try:
        summary_doc = json.loads(lines[-1])
    except ValueError as exc:
        raise _RustScannerError("scanner summary is not valid JSON") from exc
    if not isinstance(summary_doc, dict) or set(summary_doc) != {"summary"}:
        raise _RustScannerError("scanner summary line has the wrong shape")
    summary = summary_doc["summary"]
    if not isinstance(summary, dict) or set(summary) != {"partial", "warnings"}:
        raise _RustScannerError("scanner summary fields are wrong")
    partial = summary["partial"]
    warnings = summary["warnings"]
    if not isinstance(partial, bool) or not isinstance(warnings, list) \
            or not all(isinstance(w, str) for w in warnings):
        raise _RustScannerError("scanner summary values have the wrong types")

    entries: list[FilesystemEntry] = []
    seen: set[str] = set()
    for line in lines[:-1]:
        try:
            doc = json.loads(line)
        except ValueError as exc:
            raise _RustScannerError("scanner entry is not valid JSON") from exc
        if not isinstance(doc, dict) or set(doc) != {"path", "kind", "size_bytes", "modified_at_ns"}:
            raise _RustScannerError("scanner entry has the wrong shape")
        relative_path = doc["path"]
        kind = doc["kind"]
        size = doc["size_bytes"]
        modified_at_ns = doc["modified_at_ns"]
        if not isinstance(relative_path, str) or not relative_path:
            raise _RustScannerError("scanner entry path is invalid")
        parts = relative_path.split("/")
        if relative_path.startswith("/") or any(part in {"", ".", ".."} for part in parts):
            raise _RustScannerError("scanner entry path escapes the scan root")
        if relative_path in seen:
            raise _RustScannerError("scanner returned a duplicate path")
        if kind not in {"file", "directory"}:
            raise _RustScannerError("scanner entry kind is invalid")
        if isinstance(modified_at_ns, bool) or not isinstance(modified_at_ns, int):
            raise _RustScannerError("scanner entry mtime is invalid")
        if kind == "directory":
            if size is not None:
                raise _RustScannerError("directory entry must have null size")
        elif isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise _RustScannerError("file entry size is invalid")
        seen.add(relative_path)
        entries.append(FilesystemEntry(relative_path, kind, size, modified_at_ns))
    if len(entries) > max_entries:
        raise _RustScannerError("scanner returned more entries than the limit allows")
    return entries, partial, list(warnings)


class LocalFilesystemDiscovery:
    """Scan one explicitly supplied directory without following symlinks."""

    def __init__(self, root: str | Path, *, max_depth: int = 8,
                 max_entries: int = 10_000):
        if not isinstance(root, (str, Path)) or not str(root).strip():
            raise LocalDiscoveryError("an explicit non-empty scan root is required")
        if not 1 <= max_depth <= 64:
            raise LocalDiscoveryError("max_depth must be between 1 and 64")
        if not 1 <= max_entries <= 100_000:
            raise LocalDiscoveryError("max_entries must be between 1 and 100000")
        supplied = Path(root).expanduser()
        try:
            info = supplied.lstat()
        except OSError as exc:
            raise LocalDiscoveryError("scan root cannot be accessed") from exc
        if stat.S_ISLNK(info.st_mode):
            raise LocalDiscoveryError("scan root must not be a symbolic link")
        if not stat.S_ISDIR(info.st_mode):
            raise LocalDiscoveryError("scan root must be an existing directory")
        self.root = supplied.resolve(strict=True)
        self.max_depth = max_depth
        self.max_entries = max_entries

    def scan(self) -> LocalDiscoveryResult:
        """Scan with the Rust accelerator when present and trustworthy.

        Falls back to the reference Python scanner on *any* doubt. The two
        paths are required to agree on complete scans (see
        `tests/test_rust_scanner.py`); where they may legitimately differ
        (entry-limit cut points, non-UTF-8 names) the Python result wins.
        """
        try:
            return self._scan_with_rust()
        except _RustScannerError:
            return self._scan_python()

    def _scan_with_rust(self) -> LocalDiscoveryResult:
        binary = _find_scanner_binary()
        if binary is None:
            raise _RustScannerError("odp-scanner binary not found")
        command = [
            str(binary), "scan",
            "--root", str(self.root),
            "--max-depth", str(self.max_depth),
            "--max-entries", str(self.max_entries),
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, timeout=120, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise _RustScannerError("scanner could not be run") from exc
        if completed.returncode != 0:
            raise _RustScannerError("scanner exited non-zero")
        try:
            text = completed.stdout.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _RustScannerError("scanner output is not UTF-8") from exc
        entries, partial, warnings = _parse_rust_output(
            text, max_entries=self.max_entries)
        if any(warning in _RUST_FALLBACK_WARNINGS for warning in warnings):
            raise _RustScannerError("scanner result needs the Python reference path")
        entries.sort(key=lambda item: item.relative_path.casefold())
        return LocalDiscoveryResult(
            str(self.root), tuple(entries), partial,
            tuple(dict.fromkeys(warnings)),
        )

    def _scan_python(self) -> LocalDiscoveryResult:
        entries: list[FilesystemEntry] = []
        warnings: list[str] = []
        partial = False
        pending: list[tuple[Path, int]] = [(self.root, 0)]

        while pending:
            directory, depth = pending.pop()
            subdirectories: list[Path] = []
            try:
                with os.scandir(directory) as children:
                    for child in children:
                        try:
                            if child.is_symlink():
                                warnings.append("symbolic links were skipped")
                                continue
                            metadata = child.stat(follow_symlinks=False)
                        except OSError:
                            warnings.append("one or more entries changed or could not be inspected")
                            partial = True
                            continue

                        if stat.S_ISDIR(metadata.st_mode):
                            kind, size = "directory", None
                        elif stat.S_ISREG(metadata.st_mode):
                            kind, size = "file", metadata.st_size
                        else:
                            warnings.append("non-regular filesystem entries were skipped")
                            continue

                        # Probe one valid item beyond the limit. This avoids
                        # falsely marking an exactly-full scan as incomplete.
                        if len(entries) >= self.max_entries:
                            partial = True
                            warnings.append(_ENTRY_LIMIT_WARNING)
                            return LocalDiscoveryResult(
                                str(self.root), tuple(entries), partial,
                                tuple(dict.fromkeys(warnings))
                            )

                        relative = Path(child.path).relative_to(self.root).as_posix()
                        entries.append(FilesystemEntry(relative, kind, size, metadata.st_mtime_ns))
                        if kind == "directory":
                            if depth < self.max_depth:
                                subdirectories.append(Path(child.path))
                            else:
                                partial = True
                                warnings.append("depth limit reached; scan is incomplete")
            except OSError:
                warnings.append("one or more directories could not be read")
                partial = True
                continue
            pending.extend((path, depth + 1) for path in reversed(subdirectories))

        entries.sort(key=lambda item: item.relative_path.casefold())
        return LocalDiscoveryResult(
            str(self.root), tuple(entries), partial,
            tuple(dict.fromkeys(warnings))
        )
