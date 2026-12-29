"""fs_utils.py -- atomic file writes, hashing, redaction, directory helpers."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Iterator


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

def iter_source_files(root: Path) -> Iterator[Path]:
    """Yield Python/Rust source files under root, skipping build/venv dirs."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and d not in ("target", "node_modules", ".venv", "venv",
                                     "__pycache__", "build", "dist")]
        for name in filenames:
            if name.endswith((".py", ".rs")):
                yield Path(dirpath) / name
