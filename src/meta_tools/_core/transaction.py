"""transaction.py -- change-set transaction engine with rollback.

Every modification made by a meta-tool is recorded in a run directory:

    .meta_tools/runs/<run_id>/
        manifest.json       -- change-set manifest (path, pre-hash, post-hash, pre-image, tool, confidence, reason)
        preimages/           -- full pre-image of every modified file

This enables:
    meta_tools rollback <run_id>   -- restore all files from a specific run
    meta_tools rollback --last     -- restore the most recent run

Files are stored under .meta_tools/ (gitignored), never as *.bak next to source.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .fs_utils import atomic_write, sha256_file, ensure_dir, redact_value


@dataclass
class ChangeSet:
    """One modified file within a run."""

    path: str
    pre_hash: str
    post_hash: str
    pre_image: str  # full file content before modification
    tool: str
    confidence: float
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Transaction:
    """A complete run's set of changes."""

    run_id: str
    tool: str
    changes: list[ChangeSet] = field(default_factory=list)
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()

    def add_change(
        self,
        path: str,
        pre_hash: str,
        post_hash: str,
        pre_image: str,
        confidence: float,
        reason: str,
    ) -> None:
        self.changes.append(
            ChangeSet(
                path=path,
                pre_hash=pre_hash,
                post_hash=post_hash,
                pre_image=pre_image,
                tool=self.tool,
                confidence=confidence,
                reason=reason,
            )
        )

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "tool": self.tool,
            "created_at": self.created_at,
            "changes": [c.to_dict() for c in self.changes],
        }


class TransactionStore:
    """Manages run directories under .meta_tools/runs/."""

    def __init__(self, root: Path):
        self.root = root
        self.runs_dir = root / ".meta_tools" / "runs"
        ensure_dir(self.runs_dir)

    def begin(self, tool: str) -> tuple[str, Transaction]:
        import uuid

        run_id = uuid.uuid4().hex[:12]
        txn = Transaction(run_id=run_id, tool=tool)
        return run_id, txn

    def commit(self, txn: Transaction) -> Path:
        """Write the manifest and preimages to disk. Returns run dir path."""
        run_dir = self.runs_dir / txn.run_id
        preimages_dir = run_dir / "preimages"
        ensure_dir(preimages_dir)

        # Write preimages
        for change in txn.changes:
            pre_path = preimages_dir / Path(change.path).name
            # Avoid collisions: include run_id-safe hash
            safe_name = change.path.replace("/", "__").replace("\\", "__")
            pre_path = preimages_dir / safe_name
            atomic_write(pre_path, change.pre_image)

        # Write manifest
        manifest = {
            "run_id": txn.run_id,
            "tool": txn.tool,
            "created_at": txn.created_at,
            "changes": [c.to_dict() for c in txn.changes],
        }
        manifest_path = run_dir / "manifest.json"
        atomic_write(manifest_path, json.dumps(manifest, indent=2))
        return run_dir

    def list_runs(self) -> list[Path]:
        if not self.runs_dir.exists():
            return []
        return sorted(
            [p for p in self.runs_dir.iterdir() if p.is_dir() and (p / "manifest.json").exists()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

    def load_manifest(self, run_id: str) -> Optional[dict]:
        manifest_path = self.runs_dir / run_id / "manifest.json"
        if not manifest_path.exists():
            return None
        with open(manifest_path, "r") as f:
            return json.load(f)

    def get_preimage(self, run_id: str, safe_name: str) -> Optional[str]:
        pre_path = self.runs_dir / run_id / "preimages" / safe_name
        if not pre_path.exists():
            return None
        return pre_path.read_text(encoding="utf-8", errors="replace")


def rollback_run(store: TransactionStore, run_id: str) -> tuple[int, list[str]]:
    """Roll back all changes in a run. Returns (changes_reverted, files_restored)."""
    manifest = store.load_manifest(run_id)
    if manifest is None:
        return 0, []

    restored = []
    for change in manifest.get("changes", []):
        path = change["path"]
        pre_image = change.get("pre_image")
        if pre_image is None:
            # Try to load from preimages dir
            safe_name = path.replace("/", "__").replace("\\", "__")
            pre_image = store.get_preimage(run_id, safe_name)
        if pre_image is None:
            continue

        p = Path(path)
        try:
            atomic_write(p, pre_image)
            restored.append(path)
        except OSError:
            continue

    return len(restored), restored


def rollback_last(store: TransactionStore) -> tuple[int, list[str], Optional[str]]:
    """Roll back the most recent run. Returns (changes, files, run_id or None)."""
    runs = store.list_runs()
    if not runs:
        return 0, [], None
    latest = runs[0]
    run_id = latest.name
    count, files = rollback_run(store, run_id)
    return count, files, run_id
