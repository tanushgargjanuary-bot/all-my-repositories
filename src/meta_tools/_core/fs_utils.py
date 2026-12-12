"""fs_utils.py -- atomic file writes, hashing, redaction, directory helpers."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Optional


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def atomic_write(path: str | Path, content: str, encoding: str = "utf-8") -> None:
    """Write content to path atomically (write to temp, then rename)."""
    p = Path(path)
    ensure_dir(p.parent)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".tmp_")
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(content)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sha256_file(path: str | Path) -> str:
    """Return SHA-256 hex digest of a file's contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def redact_value(value: str, keep: int = 4) -> str:
    """Redact a secret-like string, keeping only the last `keep` chars."""
    if len(value) <= keep:
        return "*" * len(value)
    return "*" * (len(value) - keep) + value[-keep:]


def is_text_file(path: str | Path) -> bool:
    """Quick check: try to read as UTF-8."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            f.read(4096)
        return True
    except (UnicodeDecodeError, OSError):
        return False


def read_text_safe(path: str | Path) -> Optional[str]:
    """Read a file as text, returning None if not readable/UTF-8."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None
