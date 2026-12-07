"""Read-only, non-executing local repository source-tree and dependency analyzer."""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
    "target",
}

_EXT_TO_LANG = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".rb": "Ruby",
    ".c": "C",
    ".cpp": "C++",
    ".h": "C/C++",
    ".sh": "Shell",
    ".md": "Markdown",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".json": "JSON",
    ".toml": "TOML",
}

_MANIFEST_FILES = (
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "Makefile",
    "Dockerfile",
)


@dataclass(frozen=True, slots=True)
class RepoAnalysis:
    root: str
    file_count: int
    truncated: bool
    languages: dict[str, int]
    manifests: tuple[str, ...]
    dependencies: dict[str, list[str]]
    has_tests: bool
    has_ci: bool
    top_level_entries: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_dependencies(root: Path, manifests: list[str]) -> dict[str, list[str]]:
    deps: dict[str, list[str]] = {}
    if "package.json" in manifests:
        try:
            data = json.loads((root / "package.json").read_text(encoding="utf-8"))
            pkg_deps = list((data.get("dependencies") or {}).keys())
            dev_deps = list((data.get("devDependencies") or {}).keys())
            if pkg_deps or dev_deps:
                deps["npm"] = sorted(set(pkg_deps + dev_deps))
        except (OSError, ValueError, AttributeError):
            pass

    if "pyproject.toml" in manifests:
        try:
            data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
            proj_deps = data.get("project", {}).get("dependencies", [])
            if isinstance(proj_deps, list) and proj_deps:
                deps["python_pyproject"] = [str(d) for d in proj_deps]
        except (OSError, ValueError, AttributeError):
            pass

    if "requirements.txt" in manifests:
        try:
            lines = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
            reqs = [
                line.strip()
                for line in lines
                if line.strip() and not line.strip().startswith("#")
            ]
            if reqs:
                deps["python_requirements"] = reqs
        except OSError:
            pass

    return deps


def analyze_local_repository(
    root_path: str | Path,
    *,
    max_files: int = 5000,
) -> RepoAnalysis:
    """Inspect a local repository directory without executing any code."""
    if max_files <= 0:
        raise ValueError("max_files must be positive")
    root = Path(root_path).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")

    top_level = tuple(sorted(p.name for p in root.iterdir()))
    manifests = [name for name in _MANIFEST_FILES if (root / name).is_file()]
    has_tests = any((root / d).is_dir() for d in ("tests", "test", "__tests__"))
    has_ci = (root / ".github" / "workflows").is_dir()

    languages: dict[str, int] = {}
    file_count = 0
    truncated = False

    for _dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORED_DIRS)
        for fname in filenames:
            file_count += 1
            if file_count > max_files:
                truncated = True
                break
            ext = Path(fname).suffix.lower()
            lang = _EXT_TO_LANG.get(ext)
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
        if truncated:
            break

    if truncated:
        file_count = max_files

    dependencies = _parse_dependencies(root, manifests)

    return RepoAnalysis(
        root=str(root),
        file_count=file_count,
        truncated=truncated,
        languages=dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
        manifests=tuple(manifests),
        dependencies=dependencies,
        has_tests=has_tests,
        has_ci=has_ci,
        top_level_entries=top_level,
    )


def audit_repository_readiness(root_path: str | Path) -> dict[str, Any]:
    """Audit a local repository against standard agent-readiness & CI/security practices."""
    root = Path(root_path).expanduser().resolve(strict=True)
    analysis = analyze_local_repository(root)
    checks = {
        "has_agents_md": (root / "AGENTS.md").is_file(),
        "has_readme": (root / "README.md").is_file(),
        "has_tests": analysis.has_tests,
        "has_ci": analysis.has_ci,
        "has_dependabot": (root / ".github" / "dependabot.yml").is_file(),
        "has_pre_commit": (root / ".pre-commit-config.yaml").is_file(),
    }
    passed = sum(1 for v in checks.values() if v)
    missing = [k for k, v in checks.items() if not v]
    return {
        "root": str(root),
        "score": f"{passed}/{len(checks)}",
        "passed": passed,
        "total": len(checks),
        "checks": checks,
        "missing": missing,
    }


def portfolio_summary(registry_db: str | Path) -> dict[str, Any]:
    """Summarize all indexed repositories in a ProviderRegistry SQLite database."""
    from odp_core.provider_registry import ProviderRegistry

    resources = ProviderRegistry(registry_db).list_resources()
    by_provider: dict[str, int] = {}
    enabled_count = 0
    for res in resources:
        prov = str(res.get("provider", "unknown"))
        by_provider[prov] = by_provider.get(prov, 0) + 1
        if res.get("enabled"):
            enabled_count += 1
    return {
        "registry": str(registry_db),
        "total_resources": len(resources),
        "enabled": enabled_count,
        "disabled": len(resources) - enabled_count,
        "by_provider": dict(sorted(by_provider.items())),
    }


def export_portfolio_snapshot(
    registry_db: str | Path,
    out_path: str | Path,
) -> dict[str, Any]:
    """Export a secret-free JSON snapshot of all indexed repositories for AI agents."""
    from odp_core.provider_registry import ProviderRegistry

    resources = ProviderRegistry(registry_db).list_resources()
    snapshot = {
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "total_resources": len(resources),
        "repositories": [
            {
                "provider": r.get("provider"),
                "display_name": r.get("display_name"),
                "classification": r.get("classification"),
                "enabled": bool(r.get("enabled")),
                "source_uri": r.get("source_uri"),
            }
            for r in resources
        ],
    }
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(dest.suffix + ".tmp")
    tmp_dest.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    os.replace(tmp_dest, dest)
    return {"out": str(dest), "total_resources": len(resources)}
