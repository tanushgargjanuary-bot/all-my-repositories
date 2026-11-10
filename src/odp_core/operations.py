"""Single-host operations: consistent SQLite backups, verification and restore."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

_FORMAT_VERSION = 1
_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")


class OperationsError(RuntimeError):
    """Raised when an operational action cannot complete safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _integrity(path: Path) -> None:
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("PRAGMA integrity_check").fetchall()
            if rows != [("ok",)]:
                raise OperationsError(f"SQLite integrity check failed: {path.name}")
    except sqlite3.Error as exc:
        raise OperationsError(f"SQLite database is not readable: {path.name}") from exc


def health_check(databases: Mapping[str, str | Path]) -> dict:
    """Check file presence and SQLite integrity. Never changes database contents."""
    checks = []
    for name, raw_path in sorted(databases.items()):
        if not _NAME.fullmatch(name):
            raise ValueError(f"invalid database name: {name!r}")
        path = Path(raw_path)
        item = {"name": name, "present": path.is_file(), "integrity": "unknown"}
        if item["present"]:
            try:
                _integrity(path)
                item["integrity"] = "ok"
            except OperationsError:
                item["integrity"] = "failed"
        checks.append(item)
    return {"healthy": bool(checks) and all(x["present"] and x["integrity"] == "ok" for x in checks),
            "checked_at": datetime.now(timezone.utc).isoformat(), "databases": checks}


def create_backup(databases: Mapping[str, str | Path], destination: str | Path) -> Path:
    """Create verified, consistent SQLite snapshots and a checksum manifest.

    The destination must not exist. The SQLite backup API includes committed WAL
    state and does not copy a live database file byte-for-byte.
    """
    if not databases:
        raise ValueError("at least one database is required")
    target = Path(destination)
    if target.exists():
        raise FileExistsError("backup destination already exists")
    names = list(databases)
    if len(set(names)) != len(names) or any(not _NAME.fullmatch(n) for n in names):
        raise ValueError("database names must be unique safe identifiers")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    entries = []
    try:
        for name, raw_source in sorted(databases.items()):
            source = Path(raw_source)
            if not source.is_file():
                raise OperationsError(f"source database is missing: {name}")
            output = staging / f"{name}.sqlite3"
            try:
                with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
                    with closing(sqlite3.connect(output)) as dst:
                        src.backup(dst)
                        result = dst.execute("PRAGMA integrity_check").fetchall()
                        if result != [("ok",)]:
                            raise OperationsError(f"backup integrity check failed: {name}")
                        version = int(dst.execute("PRAGMA user_version").fetchone()[0])
            except sqlite3.Error as exc:
                raise OperationsError(f"could not back up database: {name}") from exc
            entries.append({"name": name, "file": output.name, "sha256": _sha256(output),
                            "size_bytes": output.stat().st_size, "user_version": version})
        manifest = {"format_version": _FORMAT_VERSION,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "databases": entries}
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.replace(staging, target)
        return target
    except Exception:
        import shutil
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backup(backup_dir: str | Path) -> dict:
    root = Path(backup_dir)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OperationsError("backup manifest is missing or invalid") from exc
    if manifest.get("format_version") != _FORMAT_VERSION or not isinstance(manifest.get("databases"), list):
        raise OperationsError("unsupported backup manifest")
    seen = set()
    verified = []
    for item in manifest["databases"]:
        if not isinstance(item, dict):
            raise OperationsError("invalid manifest entry")
        name, filename = item.get("name"), item.get("file")
        if not isinstance(name, str) or not _NAME.fullmatch(name) or filename != f"{name}.sqlite3" or name in seen:
            raise OperationsError("unsafe or duplicate manifest path")
        seen.add(name)
        path = root / filename
        if not path.is_file() or path.stat().st_size != item.get("size_bytes") or _sha256(path) != item.get("sha256"):
            raise OperationsError(f"backup checksum or size mismatch: {name}")
        _integrity(path)
        verified.append(name)
    if not verified:
        raise OperationsError("backup contains no databases")
    return {"valid": True, "databases": verified, "created_at": manifest.get("created_at")}


def restore_backup(backup_dir: str | Path, destination_dir: str | Path) -> list[Path]:
    """Restore verified snapshots into a new directory; never overwrite existing data."""
    verify_backup(backup_dir)
    target = Path(destination_dir)
    if target.exists():
        raise FileExistsError("restore destination already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.restore.", dir=target.parent))
    restored = []
    try:
        manifest = json.loads((Path(backup_dir) / "manifest.json").read_text(encoding="utf-8"))
        for item in manifest["databases"]:
            source = Path(backup_dir) / item["file"]
            output = staging / item["file"]
            with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(output)) as dst:
                src.backup(dst)
            _integrity(output)
            if _sha256(output) != item["sha256"]:
                raise OperationsError(f"restored database differs from snapshot: {item['name']}")
            restored.append(target / item["file"])
        os.replace(staging, target)
        return restored
    except Exception:
        import shutil
        shutil.rmtree(staging, ignore_errors=True)
        raise
