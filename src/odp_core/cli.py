"""Operator CLI. External discovery is read-only and requires explicit scope."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from .discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from .github_discovery import DiscoveryError, GitHubReadOnlyClient
from .operations import (OperationsError, create_backup, health_check, restore_backup,
                         verify_backup, consistency_check, resolve_interrupted_action)
from .provider_registry import ProviderRegistry
from .portfolio_workflows import PortfolioWorkflowStore, WorkflowError, build_context_packet


def _databases(values: list[str]) -> dict[str, Path]:
    result = {}
    for value in values:
        if "=" not in value:
            raise ValueError("database arguments must use NAME=PATH")
        name, path = value.split("=", 1)
        if not name or not path or name in result:
            raise ValueError("database names and paths must be unique and non-empty")
        result[name] = Path(path)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="odp", description="Personal Digital Operations Platform")
    commands = parser.add_subparsers(dest="command", required=True)
    health = commands.add_parser("health", help="check SQLite database integrity")
    health.add_argument("--db", action="append", required=True, metavar="NAME=PATH")
    backup = commands.add_parser("backup", help="create verified SQLite snapshots")
    backup.add_argument("--db", action="append", required=True, metavar="NAME=PATH")
    backup.add_argument("--output", required=True)
    verify = commands.add_parser("verify-backup", help="verify a backup manifest and snapshots")
    verify.add_argument("backup_dir")
    restore = commands.add_parser("restore", help="restore into a new directory")
    restore.add_argument("backup_dir")
    restore.add_argument("--output", required=True)
    consistency = commands.add_parser("consistency", help="inspect cross-store consistency")
    consistency.add_argument("--security-db", required=True)
    consistency.add_argument("--registry-db", required=True)
    consistency.add_argument("--orchestration-db", required=True)
    consistency.add_argument("--intelligence-db", required=True)
    resolve = commands.add_parser("resolve-action", help="record an operator-verified action outcome")
    resolve.add_argument("--security-db", required=True)
    resolve.add_argument("--orchestration-db", required=True)
    resolve.add_argument("--action-id", required=True)
    resolve.add_argument("--outcome", choices=("succeeded", "failed"), required=True)
    resolve.add_argument("--observed-revision", required=True)
    resolve.add_argument("--evidence", required=True)
    resolve.add_argument("--operator-id", required=True)

    local = commands.add_parser("discover-local", help="scan one explicitly selected local directory")
    local.add_argument("--root", required=True)
    local.add_argument("--db", required=True, help="separate provider registry SQLite file")
    local.add_argument("--max-depth", type=int, default=8)
    local.add_argument("--max-entries", type=int, default=10_000)

    github = commands.add_parser("discover-github", help="discover all accessible GitHub repositories or an explicit allowlist")
    github.add_argument("--allow", action="append", metavar="OWNER/REPOSITORY", help="optional repository filter")
    github.add_argument("--db", required=True, help="separate provider registry SQLite file")
    github.add_argument("--token-env", default="ODP_GITHUB_TOKEN",
                        help="environment variable containing a least-privilege token")
    github.add_argument("--max-pages", type=int, default=10)
    github.add_argument("--timeout", type=int, default=10)
    github.add_argument("--history-db", help="separate SQLite database for durable scan history")

    history = commands.add_parser("scan-history", help="show recent portfolio discovery runs")
    history.add_argument("--db", required=True, help="workflow SQLite database")
    history.add_argument("--provider", default="github")
    history.add_argument("--limit", type=int, default=20)

    inspect = commands.add_parser(
        "inspect-github",
        help="inspect bounded repository source at one immutable Git commit",
    )
    inspect.add_argument("repository", metavar="OWNER/REPOSITORY")
    inspect.add_argument("--db", required=True, help="provider registry SQLite file")
    inspect.add_argument("--workflow-db", help="workflow SQLite file; defaults beside registry")
    inspect.add_argument("--revision", help="immutable commit SHA; defaults to indexed branch tip")
    inspect.add_argument("--packet", help="write an evidence-linked JSON context packet")
    inspect.add_argument("--token-env", default="ODP_GITHUB_TOKEN")
    inspect.add_argument("--timeout", type=int, default=10)
    inspect.add_argument("--max-entries", type=int, default=5000)
    inspect.add_argument("--max-file-bytes", type=int, default=256000)
    inspect.add_argument("--max-total-bytes", type=int, default=2000000)

    listing = commands.add_parser("repos-list", help="list repositories in the local portfolio registry")
    listing.add_argument("--db", required=True)
    listing.add_argument("--query", default="")
    show = commands.add_parser("repos-show", help="show one repository by OWNER/REPOSITORY")
    show.add_argument("repository")
    show.add_argument("--db", required=True)
    context = commands.add_parser("context", help="generate a metadata-based agent context packet")
    context.add_argument("repository")
    context.add_argument("--db", required=True)
    context.add_argument("--output", required=True)
    return parser


def _discover_local(args) -> int:
    root = Path(args.root).expanduser().resolve(strict=True)
    db_path = Path(args.db).expanduser().resolve(strict=False)
    if db_path == root or root in db_path.parents:
        raise ValueError("provider registry database must be outside the scanned root")
    adapter = LocalFilesystemDiscoveryAdapter(
        root, max_depth=args.max_depth, max_entries=args.max_entries
    )
    batch = adapter.discover()
    ids = ProviderRegistry(db_path).record_adapter_batch(adapter, batch)
    print(json.dumps({
        "provider": "localfs", "resources_recorded": len(ids),
        "partial": batch.partial, "warnings": list(batch.warnings),
        "registry": str(db_path),
    }, indent=2))
    return 3 if batch.partial else 0


def _discover_github(args) -> int:
    token = os.environ.get(args.token_env, "")
    if not token.strip():
        raise ValueError(f"required token environment variable is not set: {args.token_env}")
    client = GitHubReadOnlyClient(
        token, set(args.allow) if args.allow else None, max_pages=args.max_pages, timeout=args.timeout
    )
    history_path = Path(args.history_db) if args.history_db else Path(str(args.db) + ".workflow.sqlite3")
    if Path(args.db).expanduser().resolve() == history_path.expanduser().resolve():
        raise ValueError("registry and workflow databases must be separate files")
    # Store a one-way credential fingerprint as the scan identity; never persist the token.
    identity = "credential:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
    workflow = PortfolioWorkflowStore(history_path)
    scan_id = workflow.start_scan("github", identity)
    adapter = GitHubDiscoveryAdapter(client)
    try:
        batch = adapter.discover()
        ids = ProviderRegistry(args.db).record_adapter_batch(adapter, batch)
        scan = workflow.finish_scan(
            scan_id,
            items=((item.provider_resource_id, item.display_name) for item in batch.observations),
            pages=getattr(client, "last_pages", None) or 0,
            complete=not batch.partial,
            warnings=batch.warnings,
        )
        report = {
            "provider": "github", "resources_recorded": len(ids),
            "partial": batch.partial, "warnings": list(batch.warnings),
            "scope": "allowlist" if args.allow else "all-accessible",
            "registry": str(Path(args.db)), "history_db": str(history_path),
            "scan": scan,
        }
        print(json.dumps(report, indent=2))
        return 3 if batch.partial else 0
    except DiscoveryError as exc:
        # Preserve a durable failure record; do not touch existing inventory.
        scan = workflow.finish_scan(
            scan_id, items=(), pages=getattr(client, "last_pages", None) or 0,
            complete=False, error=str(exc),
        )
        print(json.dumps({
            "provider": "github", "resources_recorded": 0, "partial": False,
            "scope": "allowlist" if args.allow else "all-accessible",
            "registry": str(Path(args.db)), "history_db": str(history_path),
            "scan": scan, "error": str(exc),
        }, indent=2))
        return 2



def _inspect_github(args) -> int:
    """Inspect bounded source at one immutable commit; never execute target code."""
    if not 1 <= args.timeout <= 60:
        raise ValueError("--timeout must be between 1 and 60")
    if not 1 <= args.max_entries <= 5000:
        raise ValueError("--max-entries must be between 1 and 5000")
    if not 1 <= args.max_file_bytes <= 256000:
        raise ValueError("--max-file-bytes must be between 1 and 256000")
    if not 1 <= args.max_total_bytes <= 2000000:
        raise ValueError("--max-total-bytes must be between 1 and 2000000")
    registry_path = Path(args.db).expanduser()
    workflow_path = (
        Path(args.workflow_db).expanduser()
        if args.workflow_db else Path(str(registry_path) + ".workflow.sqlite3")
    )
    if registry_path.resolve() == workflow_path.resolve():
        raise ValueError("registry and workflow databases must be separate files")
    token = os.environ.get(args.token_env, "").strip()
    if not token:
        raise ValueError(f"required token environment variable is not set: {args.token_env}")
    row = _find_repository(str(registry_path), args.repository)
    metadata = row["metadata"]
    full_name = str(metadata.get("full_name") or row["display_name"])
    revision = args.revision
    revision_source = "explicit" if revision else "default-branch-tip"
    if revision is not None and (
        len(revision) not in {40, 64}
        or any(char not in "0123456789abcdefABCDEF" for char in revision)
    ):
        raise ValueError("--revision must be a full immutable Git commit SHA")
    client = GitHubReadOnlyClient(token, {full_name}, timeout=args.timeout)
    if revision is None:
        branch = metadata.get("default_branch")
        if not isinstance(branch, str) or not branch:
            raise ValueError("repository has no indexed default branch; refresh inventory or pass --revision")
        revision = client.default_branch_revision(full_name, branch)
    snapshot = client.inspect_repository(
        full_name, revision,
        max_entries=args.max_entries,
        max_file_bytes=args.max_file_bytes,
        max_total_bytes=args.max_total_bytes,
    )
    store = PortfolioWorkflowStore(workflow_path)
    snapshot_id = store.store_snapshot(
        provider="github",
        native_id=str(row["provider_resource_id"]),
        full_name=full_name,
        revision=revision,
        tree=[],
        facts=snapshot,
    )
    report = {
        "repository": full_name,
        "source_revision": revision,
        "revision_source": revision_source,
        "snapshot_id": snapshot_id,
        "tree_entry_count": snapshot["tree_entry_count"],
        "file_count": snapshot["file_count"],
        "selected_files": snapshot["selected_files"],
        "skipped_count": snapshot["skipped_count"],
        "skipped_reasons": snapshot["skipped_reasons"],
        "content_incomplete": snapshot["content_incomplete"],
        "redacted_files": snapshot["redacted_files"],
        "total_bytes_read": snapshot["total_bytes_read"],
        "execution_performed": False,
        "workflow_db": str(workflow_path),
    }
    if args.packet:
        packet_path = Path(args.packet).expanduser()
        packet_path.parent.mkdir(parents=True, exist_ok=True)
        packet = build_context_packet(
            repository=full_name, revision=revision, snapshot=snapshot
        )
        packet_path.write_text(
            json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        report["packet"] = str(packet_path)
    print(json.dumps(report, indent=2))
    return 3 if snapshot["content_incomplete"] else 0


def _repository_rows(db_path: str) -> list[dict[str, object]]:
    return [row for row in ProviderRegistry(db_path).list_resources()
            if row["provider"] == "github" and row["resource_type"] == "repository"]


def _find_repository(db_path: str, full_name: str) -> dict[str, object]:
    matches = [row for row in _repository_rows(db_path)
               if str(row["metadata"].get("full_name", "")).casefold() == full_name.casefold()]
    if not matches:
        raise ValueError(f"repository is not present in the local inventory: {full_name}")
    if len(matches) != 1:
        raise ValueError(f"repository identity is ambiguous: {full_name}")
    return matches[0]


def _repos_list(args) -> int:
    rows = _repository_rows(args.db)
    query = args.query.casefold().strip()
    if query:
        rows = [row for row in rows if query in str(row["display_name"]).casefold()
                or query in str(row["metadata"].get("description") or "").casefold()]
    print(json.dumps({"count": len(rows), "repositories": rows}, indent=2))
    return 0


def _repos_show(args) -> int:
    print(json.dumps(_find_repository(args.db, args.repository), indent=2))
    return 0


def _context(args) -> int:
    row = _find_repository(args.db, args.repository)
    metadata = row["metadata"]
    lines = [
        f"# Agent Context: {metadata.get('full_name', args.repository)}",
        "",
        "> Generated from the local portfolio registry. Metadata only.",
        "> Read the live repository instructions and source before making changes.",
        "",
        "## Repository identity",
        f"- Repository: {metadata.get('full_name', args.repository)}",
        f"- URL: {row.get('canonical_uri') or 'Unknown'}",
        f"- Provider ID: {row.get('provider_resource_id')}",
        f"- Visibility: {metadata.get('visibility', 'Unknown')}",
        f"- Default branch: {metadata.get('default_branch') or 'Unknown'}",
        f"- Archived: {metadata.get('archived', 'Unknown')}",
        f"- Last observed: {row.get('observed_at') or 'Unknown'}",
        f"- Freshness: {row.get('freshness')}",
        "",
        "## Description",
        str(metadata.get("description") or "No description is recorded."),
        "",
        "## Agent instructions",
        "1. Fetch the current default branch before work.",
        "2. Read the target repository's AGENTS.md and relevant documentation.",
        "3. Inspect source and tests. This packet is not a code audit.",
        "4. Follow the target repository's permissions and approval rules.",
        "5. The hub does not grant access or write permission.",
        "",
        "## Known gaps",
        "- Source tree, dependencies, architecture, tests, CI, issues and PRs are not indexed.",
        "- This packet does not include chat history or credentials.",
        "",
    ]
    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"created": str(output), "repository": metadata.get("full_name"),
                      "source_observed_at": row.get("observed_at")}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "health":
            result = health_check(_databases(args.db))
            print(json.dumps(result, indent=2))
            return 0 if result["healthy"] else 2
        if args.command == "backup":
            path = create_backup(_databases(args.db), args.output)
            print(json.dumps({"created": str(path), "verified": verify_backup(path)}, indent=2))
            return 0
        if args.command == "verify-backup":
            print(json.dumps(verify_backup(args.backup_dir), indent=2))
            return 0
        if args.command == "restore":
            paths = restore_backup(args.backup_dir, args.output)
            print(json.dumps({"restored": [str(p) for p in paths]}, indent=2))
            return 0
        if args.command == "consistency":
            result = consistency_check(
                security_db=args.security_db, registry_db=args.registry_db,
                orchestration_db=args.orchestration_db, intelligence_db=args.intelligence_db,
            )
            print(json.dumps(result, indent=2))
            return 0 if result.get("healthy") else 2
        if args.command == "resolve-action":
            result = resolve_interrupted_action(
                security_db=args.security_db, orchestration_db=args.orchestration_db,
                action_id=args.action_id, outcome=args.outcome,
                observed_revision=args.observed_revision, evidence=args.evidence,
                operator_id=args.operator_id,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "discover-local":
            return _discover_local(args)
        if args.command == "discover-github":
            return _discover_github(args)
        if args.command == "scan-history":
            result = PortfolioWorkflowStore(args.db).scan_history(args.provider, args.limit)
            print(json.dumps({"provider": args.provider, "count": len(result), "scans": result}, indent=2))
            return 0
        if args.command == "inspect-github":
            return _inspect_github(args)
        if args.command == "repos-list":
            return _repos_list(args)
        if args.command == "repos-show":
            return _repos_show(args)
        if args.command == "context":
            return _context(args)
    except (ValueError, FileExistsError, OperationsError, DiscoveryError, WorkflowError, OSError) as exc:
        print(f"odp: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
