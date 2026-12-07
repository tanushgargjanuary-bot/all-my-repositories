"""config.py -- meta-tools configuration from .meta_tools/config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class MetaConfig:
    python_floor: tuple[int, int] = (3, 11)
    report_dir: str = ".meta_tools/reports"
    backup_dir: str = ".meta_tools/runs"
    max_fix_attempts: int = 3
    max_heal_cycles: int = 5
    min_confidence: float = 0.7
    per_tool_timeout: int = 300  # seconds
    max_findings_cap: int = 1000
    ratchet_mode: bool = True  # "no new debt" - don't re-alarm pre-existing issues
    auto_patch_paths: list[str] = field(default_factory=list)
    review_required_paths: list[str] = field(default_factory=list)
    gitignore_patterns: list[str] = field(default_factory=lambda: [".meta_tools/"])


def load_config(root: Path | None = None) -> MetaConfig:
    """Load config from .meta_tools/config.toml, returning defaults if missing."""
    if root is None:
        root = Path.cwd()
    cfg_path = root / ".meta_tools" / "config.toml"
    cfg = MetaConfig()
    if not cfg_path.exists():
        return cfg
    try:
        with open(cfg_path, "rb") as f:
            data = tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError):
        return cfg

    meta = data.get("meta_tools", {})
    if "python_floor" in meta:
        pf = meta["python_floor"]
        cfg.python_floor = (int(pf[0]), int(pf[1]))
    cfg.report_dir = meta.get("report_dir", cfg.report_dir)
    cfg.backup_dir = meta.get("backup_dir", cfg.backup_dir)
    cfg.max_fix_attempts = int(meta.get("max_fix_attempts", cfg.max_fix_attempts))
    cfg.max_heal_cycles = int(meta.get("max_heal_cycles", cfg.max_heal_cycles))
    cfg.min_confidence = float(meta.get("min_confidence", cfg.min_confidence))
    cfg.per_tool_timeout = int(meta.get("per_tool_timeout", cfg.per_tool_timeout))
    cfg.max_findings_cap = int(meta.get("max_findings_cap", cfg.max_findings_cap))
    cfg.ratchet_mode = bool(meta.get("ratchet_mode", cfg.ratchet_mode))
    cfg.auto_patch_paths = list(meta.get("auto_patch_paths", []))
    cfg.review_required_paths = list(meta.get("review_required_paths", []))
    return cfg
