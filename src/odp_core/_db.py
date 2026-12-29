"""Shared SQLite connection setup for the odp_core stores.

Every store used to repeat its own ``_connect`` boilerplate, and the copies
had already drifted — one store silently ran without foreign-key
enforcement. The pragmas now live in exactly one place; a store opts out
of foreign keys explicitly where it always has.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def connect_store(path: str | Path, *, foreign_keys: bool = True) -> sqlite3.Connection:
    """Open a store connection with the standard odp_core pragmas.

    WAL and FULL synchronous only apply to file-backed databases; on
    ``:memory:`` they are no-ops, so they are skipped rather than issued.
    """
    db = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    if foreign_keys:
        db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=10000")
    if str(path) != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
    return db
