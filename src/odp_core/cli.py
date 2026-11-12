"""Operator CLI. External discovery is read-only and requires explicit scope."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
from pathlib import Path

from .discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from .github_discovery import DiscoveryError, GitHubReadOnlyClient
from .operations import (
    OperationsError,
    consistency_check,
    create_backup,
    health_check,
    resolve_interrupted_action,
    restore_backup,
    verify_backup,
)
from .portfolio_workflows import (
    PortfolioWorkflowStore,
    ScopeDenied,
    WorkflowError,
    build_context_packet,
)
from .provider_registry import ProviderRegistry, ResourceRow


class CliUsageError(ValueError):
    """Operator input error. Reported as a usage failure, never as a traceback."""


EXPORT_FIELDS = (
    "provider",
    "provider_resource_id",
    "full_name",
    "visibility",
    "default_branch",
    "archived",
    "classification",
    "canonical_uri",
    "observed_at",
    "freshness",
)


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
    resolve = commands.add_parser(
        "resolve-action", help="record an operator-verified action outcome"
    )
    resolve.add_argument("--security-db", required=True)
    resolve.add_argument("--orchestration-db", required=True)
    resolve.add_argument("--action-id", required=True)
    resolve.add_argument("--outcome", choices=("succeeded", "failed"), required=True)
    resolve.add_argument("--observed-revision", required=True)
    resolve.add_argument("--evidence", required=True)
    resolve.add_argument("--operator-id", required=True)

    local = commands.add_parser(
        "discover-local", help="scan one explicitly selected local directory"
    )
    local.add_argument("--root", required=True)
    local.add_argument("--db", required=True, help="separate provider registry SQLite file")
    local.add_argument("--max-depth", type=int, default=8)
    local.add_argument("--max-entries", type=int, default=10_000)

    github = commands.add_parser(
        "discover-github",
        help="discover all accessible GitHub repositories or an explicit allowlist",
    )
    github.add_argument(
        "--allow", action="append", metavar="OWNER/REPOSITORY", help="optional repository filter"
    )
    github.add_argument("--db", required=True, help="separate provider registry SQLite file")
    github.add_argument(
        "--workflow-db",
        metavar="PATH",
        help="optional workflow SQLite file; enables persistent scan history",
    )
    github.add_argument(
        "--token-env",
        default="ODP_GITHUB_TOKEN",
        help="environment variable containing a least-privilege token",
    )
    github.add_argument("--max-pages", type=int, default=10)
    github.add_argument("--timeout", type=int, default=10)

    scans = commands.add_parser("scans-list", help="list recorded scan runs for one provider")
    scans.add_argument("--workflow-db", required=True)
    scans.add_argument("--provider", default="github")
    scans.add_argument("--identity", help="restrict to one credential identity")
    scans.add_argument("--limit", type=int, default=20)
    status = commands.add_parser("scan-status", help="show scan completeness and freshness")
    status.add_argument("--workflow-db", required=True)
    status.add_argument("--provider", default="github")
    status.add_argument("--identity", required=True)
    status.add_argument("--db", help="optional provider registry file; adds inventory totals")

    inspect = commands.add_parser(
        "inspect-github",
        help="read one repository's tree and selected manifests at an immutable revision",
    )
    inspect.add_argument("repository", metavar="OWNER/REPOSITORY")
    inspect.add_argument(
        "--db", required=True, help="provider registry used to resolve the default branch"
    )
    inspect.add_argument(
        "--workflow-db", required=True, help="workflow database that stores the immutable snapshot"
    )
    inspect.add_argument(
        "--revision", help="commit SHA; defaults to the indexed default branch tip"
    )
    inspect.add_argument("--packet", help="also write an evidence-linked JSON context packet here")
    inspect.add_argument("--token-env", default="ODP_GITHUB_TOKEN")
    inspect.add_argument("--timeout", type=int, default=10)
    inspect.add_argument("--max-entries", type=int, default=5000)
    inspect.add_argument("--max-file-bytes", type=int, default=256_000)

    listing = commands.add_parser(
        "repos-list", help="list repositories in the local portfolio registry"
    )
    listing.add_argument("--db", required=True)
    listing.add_argument("--query", default="")
    listing.add_argument(
        "--include-stale",
        action="store_true",
        help="include observations older than the freshness window",
    )
    export = commands.add_parser("repos-export", help="export the inventory as JSON or CSV")
    export.add_argument("--db", required=True)
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--output", help="write to this path instead of stdout")
    export.add_argument("--query", default="")
    export.add_argument("--include-stale", action="store_true")
    show = commands.add_parser("repos-show", help="show one repository by OWNER/REPOSITORY")
    show.add_argument("repository")
    show.add_argument("--db", required=True)
    context = commands.add_parser("context", help="generate a metadata-based agent context packet")
    context.add_argument("repository")
    context.add_argument("--db", required=True)
    context.add_argument("--output", required=True)
    return parser


def _discover_local(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser().resolve(strict=True)
    db_path = Path(args.db).expanduser().resolve(strict=False)
    if db_path == root or root in db_path.parents:
        raise ValueError("provider registry database must be outside the scanned root")
    adapter = LocalFilesystemDiscoveryAdapter(
        root, max_depth=args.max_depth, max_entries=args.max_entries
    )
    batch = adapter.discover()
    ids = ProviderRegistry(db_path).record_adapter_batch(adapter, batch)
    print(
        json.dumps(
            {
                "provider": "localfs",
                "resources_recorded": len(ids),
                "partial": batch.partial,
                "warnings": list(batch.warnings),
                "registry": str(db_path),
            },
            indent=2,
        )
    )
    return 3 if batch.partial else 0


def _require_distinct_stores(registry_db: str, workflow_db: str | None) -> None:
    """The registry and the workflow ledger are separate stores with separate schemas."""
    if not workflow_db:
        return
    left = Path(registry_db).expanduser().resolve()
    right = Path(workflow_db).expanduser().resolve()
    if left == right:
        raise CliUsageError(
            "--db and --workflow-db must be different files: the registry and the "
            "workflow ledger are separate stores with separate schemas"
        )


def _discover_github(args: argparse.Namespace) -> int:
    token = os.environ.get(args.token_env, "")
    if not token.strip():
        raise CliUsageError(f"required token environment variable is not set: {args.token_env}")
    _require_distinct_stores(args.db, args.workflow_db)
    allowlist = set(args.allow) if args.allow else None
    client = GitHubReadOnlyClient(token, allowlist, max_pages=args.max_pages, timeout=args.timeout)
    adapter = GitHubDiscoveryAdapter(client)

    workflow = None
    scan_id = None
    if args.workflow_db:
        workflow = PortfolioWorkflowStore(args.workflow_db)
        scan_id = workflow.start_scan("github", client.credential_identity())

    summary: dict[str, object] = {}
    try:
        batch = adapter.discover()
        ids = ProviderRegistry(args.db).record_adapter_batch(adapter, batch)
        if workflow is not None and scan_id is not None:
            # finish_scan receives exactly what the adapter observed, so scan history and
            # the inventory cannot disagree about which repositories were seen.
            summary = workflow.finish_scan(
                scan_id,
                items=tuple(
                    (item.provider_resource_id, item.display_name) for item in batch.observations
                ),
                pages=getattr(adapter, "pages_fetched", 0),
                complete=not batch.partial,
                warnings=batch.warnings,
            )
    except BaseException as exc:
        if workflow is not None and scan_id is not None:
            # Fail closed: an aborted scan is recorded as partial so it can never
            # become the baseline that a later scan reconciles renames or deletions against.
            try:
                workflow.finish_scan(
                    scan_id,
                    items=(),
                    pages=getattr(adapter, "pages_fetched", 0),
                    complete=False,
                    warnings=(f"scan aborted: {type(exc).__name__}",),
                )
            except WorkflowError as finalise_error:
                # Leaving a "running" row silently is how a crashed scan becomes an
                # invisible baseline. Report both failures instead of swallowing one.
                print(
                    f"odp: scan {scan_id} could not be finalised as partial "
                    f"({finalise_error}); it remains 'running' and must be treated as "
                    f"incomplete",
                    file=sys.stderr,
                )
        raise

    report = {
        "provider": "github",
        "resources_recorded": len(ids),
        "partial": batch.partial,
        "warnings": list(batch.warnings),
        "scope": "allowlist" if allowlist else "all-accessible",
        "registry": str(Path(args.db)),
    }
    if summary:
        report["scan"] = {
            "scan_id": summary["scan_id"],
            "status": summary["status"],
            "discovered": summary["discovered"],
            "renames": summary["renames"],
            "deletions_inferred": summary["deletions_inferred"],
            "workflow_db": str(Path(args.workflow_db)),
        }
    print(json.dumps(report, indent=2))
    return 3 if batch.partial else 0


def _repository_rows(db_path: str) -> list[ResourceRow]:
    return [
        row
        for row in ProviderRegistry(db_path, create=False).list_resources()
        if row["provider"] == "github" and row["resource_type"] == "repository"
    ]


def _filtered_rows(args: argparse.Namespace) -> list[ResourceRow]:
    rows = _repository_rows(args.db)
    query = args.query.casefold().strip()
    if query:
        rows = [
            row
            for row in rows
            if query in str(row["display_name"]).casefold()
            or query in str(row["metadata"].get("description") or "").casefold()
        ]
    if not args.include_stale:
        rows = [row for row in rows if row["freshness"] != "outdated"]
    return rows


def _export_row(row: ResourceRow) -> dict[str, object]:
    metadata = row["metadata"]
    return {
        "provider": row["provider"],
        "provider_resource_id": row["provider_resource_id"],
        "full_name": metadata.get("full_name") or row["display_name"],
        "visibility": metadata.get("visibility", ""),
        "default_branch": metadata.get("default_branch") or "",
        "archived": metadata.get("archived", ""),
        "classification": row["classification"],
        "canonical_uri": row["canonical_uri"] or "",
        "observed_at": row["observed_at"] or "",
        "freshness": row["freshness"],
    }


def _find_repository(db_path: str, full_name: str) -> ResourceRow:
    matches = [
        row
        for row in _repository_rows(db_path)
        if str(row["metadata"].get("full_name", "")).casefold() == full_name.casefold()
    ]
    if not matches:
        raise ValueError(f"repository is not present in the local inventory: {full_name}")
    if len(matches) != 1:
        raise ValueError(f"repository identity is ambiguous: {full_name}")
    return matches[0]


def _inspect_github(args: argparse.Namespace) -> int:
    """Read a bounded, immutable-revision snapshot. Never executes repository code."""
    token = os.environ.get(args.token_env, "")
    if not token.strip():
        raise CliUsageError(f"required token environment variable is not set: {args.token_env}")
    _require_distinct_stores(args.db, args.workflow_db)
    row = _find_repository(args.db, args.repository)
    metadata = row["metadata"]
    full_name = metadata.get("full_name") or row["display_name"]

    revision = args.revision
    if not revision:
        branch = metadata.get("default_branch")
        if not branch:
            raise CliUsageError(
                "no default branch is indexed; pass --revision to pin an exact commit"
            )
        client = GitHubReadOnlyClient(token, {full_name}, timeout=args.timeout)
        revision = client.default_branch_revision(full_name, branch)

    client = GitHubReadOnlyClient(token, {full_name}, timeout=args.timeout)
    snapshot = client.inspect_repository(
        full_name, revision, max_entries=args.max_entries, max_file_bytes=args.max_file_bytes
    )

    store = PortfolioWorkflowStore(args.workflow_db)
    snapshot_id = store.store_snapshot(
        provider="github",
        native_id=str(row["provider_resource_id"]),
        full_name=full_name,
        revision=revision,
        tree=[],
        facts=snapshot,
    )

    report: dict[str, object] = {
        "repository": full_name,
        "source_revision": revision,
        "revision_source": "explicit" if args.revision else "default-branch-tip",
        "snapshot_id": snapshot_id,
        "workflow_db": str(Path(args.workflow_db)),
        "tree_entry_count": snapshot["tree_entry_count"],
        "file_count": snapshot["file_count"],
        "selected_files": snapshot["selected_files"],
        "skipped_count": snapshot["skipped_count"],
        "skipped_reasons": snapshot["skipped_reasons"],
        "content_incomplete": snapshot["content_incomplete"],
        "redacted_files": snapshot["redacted_files"],
        "total_bytes_read": snapshot["total_bytes_read"],
        "declared_test_commands": snapshot["test_commands"],
        "execution_performed": snapshot["execution_performed"],
    }
    if args.packet:
        packet = build_context_packet(repository=full_name, revision=revision, snapshot=snapshot)
        target = Path(args.packet).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8")
        report["packet"] = str(target)
    # Selected content that could not be read makes the snapshot incomplete. Policy
    # exclusions such as symlinks are reported but do not imply incompleteness.
    print(json.dumps(report, indent=2))
    return 3 if snapshot["content_incomplete"] else 0


def _repos_list(args: argparse.Namespace) -> int:
    rows = _filtered_rows(args)
    print(json.dumps({"count": len(rows), "repositories": rows}, indent=2))
    return 0


def _repos_export(args: argparse.Namespace) -> int:
    records = [_export_row(row) for row in _filtered_rows(args)]
    if args.format == "json":
        body = json.dumps(
            {"count": len(records), "repositories": records}, indent=2, ensure_ascii=False
        )
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=EXPORT_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
        body = buffer.getvalue()
    if args.output:
        target = Path(args.output).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        print(
            json.dumps(
                {"created": str(target), "format": args.format, "count": len(records)}, indent=2
            )
        )
    else:
        sys.stdout.write(body)
    return 0


def _scans_list(args: argparse.Namespace) -> int:
    store = PortfolioWorkflowStore(args.workflow_db)
    if args.identity:
        latest = store.latest_scan(args.provider, args.identity)
        runs = [latest] if latest else []
    else:
        runs = store.scan_history(args.provider, args.limit)
    print(json.dumps({"provider": args.provider, "count": len(runs), "scans": runs}, indent=2))
    return 0


def _scan_status(args: argparse.Namespace) -> int:
    store = PortfolioWorkflowStore(args.workflow_db)
    latest = store.latest_scan(args.provider, args.identity)
    if latest is None:
        print(
            f"odp: no scan recorded for {args.provider} identity {args.identity}", file=sys.stderr
        )
        return 4
    if args.db:
        # Inventory totals come from the registry store, not the workflow store. Keeping
        # the read on the owning module preserves the store boundary.
        totals: dict[str, int] = {}
        for row in ProviderRegistry(args.db, create=False).list_resources():
            if row["provider"] == args.provider:
                key = str(row["resource_type"])
                totals[key] = totals.get(key, 0) + 1
        latest["inventory_totals"] = totals
        latest["registry"] = str(Path(args.db))
    print(json.dumps(latest, indent=2))
    return 0 if latest["status"] == "complete" else 3


def _repos_show(args: argparse.Namespace) -> int:
    print(json.dumps(_find_repository(args.db, args.repository), indent=2))
    return 0


def _context(args: argparse.Namespace) -> int:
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
    print(
        json.dumps(
            {
                "created": str(output),
                "repository": metadata.get("full_name"),
                "source_observed_at": row.get("observed_at"),
            },
            indent=2,
        )
    )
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
                security_db=args.security_db,
                registry_db=args.registry_db,
                orchestration_db=args.orchestration_db,
                intelligence_db=args.intelligence_db,
            )
            print(json.dumps(result, indent=2))
            return 0 if result.get("healthy") else 2
        if args.command == "resolve-action":
            result = resolve_interrupted_action(
                security_db=args.security_db,
                orchestration_db=args.orchestration_db,
                action_id=args.action_id,
                outcome=args.outcome,
                observed_revision=args.observed_revision,
                evidence=args.evidence,
                operator_id=args.operator_id,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "discover-local":
            return _discover_local(args)
        if args.command == "discover-github":
            return _discover_github(args)
        if args.command == "inspect-github":
            return _inspect_github(args)
        if args.command == "repos-list":
            return _repos_list(args)
        if args.command == "repos-export":
            return _repos_export(args)
        if args.command == "repos-show":
            return _repos_show(args)
        if args.command == "scans-list":
            return _scans_list(args)
        if args.command == "scan-status":
            return _scan_status(args)
        if args.command == "context":
            return _context(args)
    except ScopeDenied as exc:
        print(f"odp: access denied: {exc}", file=sys.stderr)
        return 5
    except (
        ValueError,
        FileExistsError,
        OperationsError,
        DiscoveryError,
        WorkflowError,
        OSError,
    ) as exc:
        print(f"odp: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
