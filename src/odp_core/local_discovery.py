"""Bounded, read-only local filesystem discovery."""

from __future__ import annotations

import os
import stat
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


class LocalFilesystemDiscovery:
    """Scan one explicitly supplied directory without following symlinks."""

    def __init__(self, root: str | Path, *, max_depth: int = 8, max_entries: int = 10_000):
        raw_root: object = root
        if not isinstance(raw_root, (str, Path)) or not str(raw_root).strip():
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
                            warnings.append("entry limit reached; scan is incomplete")
                            return LocalDiscoveryResult(
                                str(self.root),
                                tuple(entries),
                                partial,
                                tuple(dict.fromkeys(warnings)),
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
            str(self.root), tuple(entries), partial, tuple(dict.fromkeys(warnings))
        )
