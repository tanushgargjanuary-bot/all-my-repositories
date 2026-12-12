"""policy.py -- permissions and audit layer for meta-tools.

Reads .meta_tools/policy.toml to decide whether a finding can be
auto-patched or requires human review. Maintains an append-only audit
log at .meta_tools/audit.log.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ._core.fs_utils import ensure_dir


@dataclass
class Policy:
    auto_patch_paths: list[str] = field(default_factory=list)
    review_required_paths: list[str] = field(default_factory=list)
    auto_patch_severities: list[str] = field(default_factory=lambda: ["low", "medium"])
    review_required_severities: list[str] = field(default_factory=lambda: ["critical", "high"])
    min_confidence_auto_patch: float = 0.85
    max_findings_per_run: int = 1000
    ratchet_mode: bool = True


def load_policy(root: Path | None = None) -> Policy:
    if root is None:
        root = Path.cwd()
    cfg_path = root / ".meta_tools" / "policy.toml"
    pol = Policy()
    if not cfg_path.exists():
        return pol
    try:
        with open(cfg_path, "rb") as f:
            data = tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError):
        return pol

    p = data.get("meta_tools_policy", {})
    pol.auto_patch_paths = list(p.get("auto_patch_paths", []))
    pol.review_required_paths = list(p.get("review_required_paths", []))
    pol.auto_patch_severities = list(p.get("auto_patch_severities", pol.auto_patch_severities))
    pol.review_required_severities = list(p.get("review_required_severities", pol.review_required_severities))
    pol.min_confidence_auto_patch = float(p.get("min_confidence_auto_patch", pol.min_confidence_auto_patch))
    pol.max_findings_per_run = int(p.get("max_findings_per_run", pol.max_findings_per_run))
    pol.ratchet_mode = bool(p.get("ratchet_mode", pol.ratchet_mode))
    return pol


def path_matches_any(path_str: str, patterns: list[str]) -> bool:
    """Simple glob-ish match: pattern can be a directory prefix or exact file."""
    p = Path(path_str)
    for pat in patterns:
        if pat.endswith("/"):
            # directory prefix
            if str(p).startswith(pat):
                return True
        else:
            if str(p) == pat or str(p).endswith("/" + pat):
                return True
    return False


def can_auto_patch(pol: Policy, file_path: str, severity: str, confidence: float) -> tuple[bool, str]:
    """Return (allowed, reason) for whether a finding can be auto-patched."""
    if confidence < pol.min_confidence_auto_patch:
        return False, f"confidence {confidence:.2f} below threshold {pol.min_confidence_auto_patch}"
    if severity in pol.review_required_severities:
        return False, f"severity {severity} requires review"
    if path_matches_any(file_path, pol.review_required_paths):
        return False, f"path {file_path} in review_required list"
    if path_matches_any(file_path, pol.auto_patch_paths):
        return True, "path in auto_patch list"
    if severity in pol.auto_patch_severities:
        return True, f"severity {severity} allowed for auto-patch"
    return False, f"severity {severity} not in auto_patch list"


class AuditLog:
    """Append-only audit log at .meta_tools/audit.log."""

    def __init__(self, root: Path):
        self.log_path = root / ".meta_tools" / "audit.log"
        ensure_dir(self.log_path.parent)

    def write(self, tool: str, action: str, detail: str) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        line = f"{ts} | {tool} | {action} | {detail}\n"
        with open(self.log_path, "a") as f:
            f.write(line)
