"""lock.py -- inter-process file locking for meta-tools.

Uses fcntl on Unix (available in stdlib) to prevent concurrent tool
runs from corrupting each other's change-sets.
"""

from __future__ import annotations

import fcntl
import os
from pathlib import Path


class FileLock:
    """Context manager for an OS-level file lock."""

    def __init__(self, lock_path: str | Path):
        self.lock_path = Path(lock_path)
        self._fd: int | None = None

    def __enter__(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            os.close(self._fd)
            self._fd = None
            raise TimeoutError(f"could not acquire lock on {self.lock_path}") from None
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None

    # Type hint for mypy
    _fd: int | None
