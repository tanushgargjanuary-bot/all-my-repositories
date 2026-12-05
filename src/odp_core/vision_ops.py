"""Remaining vision workflows: dependency graph, project launcher, weekly digest, cleanup suggestions, and external links."""

from __future__ import annotations

import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from odp_core.repo_analyzer import analyze_local_repository, audit_repository_readiness


def build_dependency_graph(repo_paths: list[str | Path]) -> dict[str, Any]:
    """Map declared dependencies across local repositories and compute reverse impact."""
    repos: dict[str, dict[str, list[str]]] = {}
    reverse_index: dict[str, list[str]] = {}
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(repo_paths)))) as pool:
        analyses = list(pool.map(analyze_local_repository, repo_paths))
    for analysis in analyses:
        repos[analysis.root] = analysis.dependencies
        for deps in analysis.dependencies.values():
            for dep in deps:
                pkg = dep.split(">=")[0].split("==")[0].split("<")[0].strip()
                if pkg:
                    reverse_index.setdefault(pkg, [])
                    if analysis.root not in reverse_index[pkg]:
                        reverse_index[pkg].append(analysis.root)
    return {
        "repository_count": len(repos),
        "repositories": repos,
        "impact_by_package": dict(sorted(reverse_index.items())),
    }


def launch_project(
    target_dir: str | Path,
    name: str,
    *,
    template_dir: str | Path = "templates/repo-template",
) -> dict[str, Any]:
    """Create a new project directory pre-populated with standard template files."""
    dest = Path(target_dir).expanduser().resolve(strict=False)
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"target directory is not empty: {dest}")
    tmpl = Path(template_dir).expanduser().resolve(strict=True)
    dest.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for src in sorted(tmpl.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(tmpl)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
        created.append(str(rel))
    readme = dest / "README.md"
    if not readme.exists():
        readme.write_text(f"# {name}\n\nInitialized with ODP project launcher.\n", encoding="utf-8")
        created.append("README.md")
    return {"project": name, "path": str(dest), "files_created": sorted(created)}


def weekly_shipped_digest(
    registry_db: str | Path,
    workflow_db: str | Path,
    *,
    days: int = 7,
) -> dict[str, Any]:
    """Summarize recent scans and workflow activity over the last N days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    scans = 0
    tasks = 0
    if Path(registry_db).exists():
        with closing(sqlite3.connect(registry_db)) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "scan_runs" in tables:
                scans = conn.execute(
                    "SELECT COUNT(*) FROM scan_runs WHERE started_at >= ?", (cutoff,)
                ).fetchone()[0]
    if Path(workflow_db).exists():
        with closing(sqlite3.connect(workflow_db)) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "tasks" in tables:
                tasks = conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE created_at >= ?", (cutoff,)
                ).fetchone()[0]
    return {"days": days, "recent_scans": scans, "recent_tasks": tasks}


def _check_repo_cleanup(p: str | Path) -> dict[str, Any] | None:
    analysis = analyze_local_repository(p)
    audit = audit_repository_readiness(p)
    reasons: list[str] = []
    if analysis.file_count <= 1:
        reasons.append("empty_or_stub")
    if not audit["checks"]["has_readme"]:
        reasons.append("missing_readme")
    if not audit["checks"]["has_tests"]:
        reasons.append("missing_tests")
    if reasons:
        return {"repository": analysis.root, "reasons": reasons}
    return None


def cleanup_suggestions(repo_paths: list[str | Path]) -> dict[str, Any]:
    """Identify stub, undocumented, or untested repositories for cleanup/archiving."""
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(repo_paths)))) as pool:
        results = list(pool.map(_check_repo_cleanup, repo_paths))
    suggestions = [r for r in results if r is not None]
    return {"suggestion_count": len(suggestions), "suggestions": suggestions}


class ExternalLinkStore:
    """Link repositories to external tools (Linear, Notion, Gmail, Calendar)."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS external_links (
                    resource_id TEXT NOT NULL,
                    system TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (resource_id, system, external_id)
                )
                """
            )
            conn.commit()

    def link(self, resource_id: str, system: str, external_id: str, title: str) -> dict[str, str]:
        now = datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO external_links (resource_id, system, external_id, title, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (resource_id, system, external_id, title, now),
            )
            conn.commit()
        return {"resource_id": resource_id, "system": system, "external_id": external_id, "title": title}

    def list_links(self, resource_id: str | None = None) -> list[dict[str, str]]:
        with closing(sqlite3.connect(self.db_path)) as conn:
            if resource_id:
                rows = conn.execute(
                    "SELECT resource_id, system, external_id, title, created_at FROM external_links WHERE resource_id = ?",
                    (resource_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT resource_id, system, external_id, title, created_at FROM external_links"
                ).fetchall()
        return [
            {"resource_id": r[0], "system": r[1], "external_id": r[2], "title": r[3], "created_at": r[4]}
            for r in rows
        ]
