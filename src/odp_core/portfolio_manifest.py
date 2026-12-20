"""Reconcile ``repos.toml`` against ``org.yaml`` and per-repository manifests."""

from __future__ import annotations

import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


def reconcile_portfolio(
    repos_toml_path: str | Path = "repos.toml",
    org_yaml_path: str | Path = "org.yaml",
    manifests_dir: str | Path | None = "repos",
) -> dict[str, Any]:
    """Produce a read-only coherence report comparing discovered repos against org policy."""
    repos_path = Path(repos_toml_path)
    org_path = Path(org_yaml_path)
    repos_doc = tomllib.loads(repos_path.read_text(encoding="utf-8"))
    org_doc = yaml.safe_load(org_path.read_text(encoding="utf-8")) or {}

    repos = repos_doc.get("repos") or []
    mdir = Path(manifests_dir) if manifests_dir else None
    manifest_files: set[str] = set()
    if mdir and mdir.is_dir():
        for p in mdir.glob("*.yaml"):
            manifest_files.add(p.stem)
        for p in mdir.glob("*.yml"):
            manifest_files.add(p.stem)

    tier_counts: Counter[str] = Counter()
    unclassified: list[str] = []
    missing_manifests: list[str] = []
    archived: list[str] = []
    public_count = 0
    private_count = 0

    for entry in repos:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        name = str(entry["name"])
        tier = str(entry.get("tier") or "unclassified")
        tier_counts[tier] += 1
        if entry.get("archived"):
            archived.append(name)
            continue
        vis = str(entry.get("visibility") or "UNKNOWN").upper()
        if vis == "PUBLIC":
            public_count += 1
        elif vis == "PRIVATE":
            private_count += 1
        if tier == "unclassified":
            unclassified.append(name)
        if name not in manifest_files:
            missing_manifests.append(name)

    targets = org_doc.get("tier_targets") or {}
    fail_closed = bool(
        ((org_doc.get("classification_policy") or {}).get("missing_manifest_fails_closed"))
    )

    return {
        "owner": (org_doc.get("organization") or {}).get("owner", ""),
        "total_repos": len(repos),
        "active_repos": len(repos) - len(archived),
        "public_active": public_count,
        "private_active": private_count,
        "archived_count": len(archived),
        "tier_counts": dict(sorted(tier_counts.items())),
        "org_tier_targets": targets,
        "unclassified_count": len(unclassified),
        "unclassified_repos": sorted(unclassified),
        "manifests_present": len(manifest_files),
        "missing_manifest_count": len(missing_manifests),
        "missing_manifests_fails_closed": fail_closed,
        "status": "needs_classification" if (missing_manifests and fail_closed) or unclassified else "coherent",
    }
