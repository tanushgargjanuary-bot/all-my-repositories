"""Operator CLI. External discovery is read-only and requires explicit scope."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from .config import Settings
from .diagnostics import configure_logging, log_event
from .discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from .errors import ODPError, ProviderError
from .github_discovery import GitHubReadOnlyClient, ResponseCache, BlobCache
from .github_writes import GitHubPullRequestAdapter
from .operations import (create_backup, health_check, restore_backup,
                         verify_backup, consistency_check, resolve_interrupted_action)
from .portfolio_workflows import PortfolioWorkflowStore, build_context_packet
from .provider_registry import ProviderRegistry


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
    github.add_argument("--jobs", type=int, default=4,
                        help="concurrent page fetches (1 = serial; max 8)")
    github.add_argument("--no-cache", action="store_true",
                        help="disable the ETag response cache for this run")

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
    inspect.add_argument("--no-cache", action="store_true",
                         help="disable the ETag response cache for this run")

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

    grant = commands.add_parser("grant-create", help="grant a local agent scoped read/analysis access")
    grant.add_argument("--registry-db", required=True)
    grant.add_argument("--workflow-db", required=True)
    grant.add_argument("--owner-id", required=True, help="local owner label; not authentication")
    grant.add_argument("--agent-id", required=True)
    grant.add_argument("--repository", required=True, metavar="OWNER/REPOSITORY")
    grant.add_argument("--action", action="append", required=True,
                       choices=("read_metadata", "read_source", "local_analysis", "create_draft",
                                "create_branch", "create_pull_request", "modify_external"))
    grant.add_argument("--data-class", action="append", required=True,
                       choices=("public", "internal", "confidential", "restricted"))
    grant.add_argument("--expires-at", required=True, help="ISO-8601 timestamp with timezone")

    revoke = commands.add_parser("grant-revoke", help="revoke a local agent grant")
    revoke.add_argument("--workflow-db", required=True)
    revoke.add_argument("--owner-id", required=True)
    revoke.add_argument("--grant-id", required=True)

    task = commands.add_parser("task-create", help="create a revision-pinned cross-repository task")
    task.add_argument("--registry-db", required=True)
    task.add_argument("--workflow-db", required=True)
    task.add_argument("--owner-id", required=True, help="local owner label; not authentication")
    task.add_argument("--agent-id", required=True)
    task.add_argument("--objective", required=True)
    task.add_argument("--target", action="append", required=True, metavar="OWNER/REPOSITORY")
    task.add_argument("--criteria", action="append", required=True)
    task.add_argument("--budget", type=int, default=100)
    task.add_argument("--deadline", required=True, help="ISO-8601 timestamp with timezone")

    tasks = commands.add_parser("task-list", help="list tasks belonging to one local owner")
    tasks.add_argument("--workflow-db", required=True)
    tasks.add_argument("--owner-id", required=True)
    tasks.add_argument("--status", choices=("queued", "running", "succeeded", "failed", "cancelled"))
    tasks.add_argument("--limit", type=int, default=50)

    task_show = commands.add_parser("task-show", help="show one task belonging to one local owner")
    task_show.add_argument("task_id")
    task_show.add_argument("--workflow-db", required=True)
    task_show.add_argument("--owner-id", required=True)

    transition = commands.add_parser("task-transition", help="advance a task using optimistic version control")
    transition.add_argument("task_id")
    transition.add_argument("--workflow-db", required=True)
    transition.add_argument("--owner-id", required=True)
    transition.add_argument("--expected-version", type=int, required=True)
    transition.add_argument("--status", required=True,
                            choices=("running", "succeeded", "failed", "cancelled"))

    proposal = commands.add_parser("proposal-create", help="submit a bounded JSON patch against a task revision")
    proposal.add_argument("--workflow-db", required=True)
    proposal.add_argument("--task-id", required=True)
    proposal.add_argument("--agent-id", required=True)
    proposal.add_argument("--resource-id", required=True)
    proposal.add_argument("--base-revision", required=True)
    proposal.add_argument("--patch-file", required=True, help="JSON object mapping safe relative paths to text")

    approve = commands.add_parser("proposal-approve", help="approve one exact proposal digest as its owner")
    approve.add_argument("--workflow-db", required=True)
    approve.add_argument("--proposal-id", required=True)
    approve.add_argument("--owner-id", required=True)
    approve.add_argument("--digest", required=True)
    approve.add_argument("--ttl-seconds", type=int, default=600)

    publish = commands.add_parser("proposal-publish", help="publish an approved proposal as a new branch and draft PR")
    publish.add_argument("--registry-db", required=True)
    publish.add_argument("--workflow-db", required=True)
    publish.add_argument("--proposal-id", required=True)
    publish.add_argument("--title", required=True)
    publish.add_argument("--body", default="Automated change. Review the diff and run CI before merging.")
    publish.add_argument("--token-env", default="ODP_GITHUB_WRITE_TOKEN")
    publish.add_argument("--confirm", required=True,
                         help='must exactly equal "PUBLISH APPROVED PROPOSAL"')
    shell = commands.add_parser("shell", aliases=["terminal"], help="start an interactive repository terminal")
    shell.add_argument("--registry-db", default="registry/registry.sqlite3")
    shell.add_argument("--workflow-db", default="registry/workflow.sqlite3")
    shell.add_argument("--owner", default="owner")
    shell.add_argument("--actor", default="owner")
    analyze = commands.add_parser("analyze", help="analyze a local repository's structure and dependencies (read-only)")
    analyze.add_argument("--path", default=".", help="local repository directory to analyze")
    analyze.add_argument("--max-files", type=int, default=5000)
    audit_repo = commands.add_parser("audit-repo", help="audit a local repository for CI, tests, AGENTS.md, dependabot, and pre-commit")
    audit_repo.add_argument("--path", default=".", help="local repository directory to audit")
    summary = commands.add_parser("portfolio-summary", help="summarize all indexed repositories in the registry")
    summary.add_argument("--db", required=True, help="path to registry SQLite database")
    convert = commands.add_parser(
        "convert-deb", help="convert a .deb into an Arch .pkg.tar.gz (read-only inspection first)")
    convert.add_argument("deb", help="path to the .deb file")
    convert.add_argument("--out", default="registry/converted", help="output directory")
    convert.add_argument("--mode", choices=["payload", "wrapper"], default="payload",
                         help="payload: copy files (default). wrapper: run the .deb via DistroBridge.")
    convert.add_argument("--name", default=None, help="override the Arch package name")
    convert.add_argument("--version", default=None, help="override the package version")
    convert.add_argument("--receipt-db", default="registry/converter.sqlite3")

    converter = commands.add_parser(
        "converter-serve", help="start the self-hosted drag-and-drop converter UI (opt-in)")
    converter.add_argument("--out", default="registry/converted")
    converter.add_argument("--receipt-db", default="registry/converter.sqlite3")
    converter.add_argument("--host", default="127.0.0.1")
    converter.add_argument("--port", type=int, default=8090)
    converter.add_argument(
        "--yes-i-want-this", action="store_true", dest="enable",
        help="turn the local converter on for this run (no environment variables needed)")

    serve = commands.add_parser("serve", help="start a read-only local HTTP API and portfolio dashboard")
    serve.add_argument("--db", default="registry/registry.sqlite3", help="path to registry SQLite database")
    # Loopback by default: this is a single-user tool on one machine, and a
    # server bound to 0.0.0.0 is reachable from every device on the network.
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    lease_acq = commands.add_parser("lease-acquire", help="acquire a time-bounded lease on a repository")
    lease_acq.add_argument("--workflow-db", required=True)
    lease_acq.add_argument("--resource-id", required=True)
    lease_acq.add_argument("--holder", required=True)
    lease_acq.add_argument("--ttl-seconds", type=int, default=300)
    lease_rel = commands.add_parser("lease-release", help="release an active repository lease")
    lease_rel.add_argument("--workflow-db", required=True)
    lease_rel.add_argument("--resource-id", required=True)
    lease_rel.add_argument("--holder", required=True)
    lease_lst = commands.add_parser("lease-list", help="list active non-expired repository leases")
    lease_lst.add_argument("--workflow-db", required=True)
    canary = commands.add_parser("template-canary", help="preview or apply standard template files to one canary repo")
    canary.add_argument("--repo", required=True)
    canary.add_argument("--template", default="templates/repo-template")
    canary.add_argument("--apply", action="store_true", help="actually write missing files (default is dry-run)")
    attn = commands.add_parser("attention", help="show daily 'what needs attention' queue")
    attn.add_argument("--db", default="registry/registry.sqlite3")
    attn.add_argument("--local-path", action="append", default=[])
    dep_graph = commands.add_parser("dep-graph", help="build a cross-repository dependency and impact graph")
    dep_graph.add_argument("--local-path", action="append", required=True)
    launcher = commands.add_parser("launch-project", help="initialize a new project from the standard template")
    launcher.add_argument("--dir", required=True)
    launcher.add_argument("--name", required=True)
    launcher.add_argument("--template", default="templates/repo-template")
    digest = commands.add_parser("weekly-digest", help="show weekly 'what did I ship' digest")
    digest.add_argument("--registry-db", default="registry/registry.sqlite3")
    digest.add_argument("--workflow-db", default="registry/workflow.sqlite3")
    digest.add_argument("--days", type=int, default=7)
    cleanup = commands.add_parser("cleanup-suggest", help="suggest stub, undocumented, or untested repos for cleanup")
    cleanup.add_argument("--local-path", action="append", required=True)
    link_ext = commands.add_parser("link-external", help="link a repository to an external tool (Linear, Notion, Gmail, Calendar)")
    link_ext.add_argument("--workflow-db", default="registry/workflow.sqlite3")
    link_ext.add_argument("--resource-id", required=True)
    link_ext.add_argument("--system", required=True)
    link_ext.add_argument("--external-id", required=True)
    link_ext.add_argument("--title", required=True)
    snap = commands.add_parser("export-snapshot", help="export a secret-free JSON portfolio snapshot for AI agents")
    snap.add_argument("--db", default="registry/registry.sqlite3")
    snap.add_argument("--out", default="registry/portfolio_snapshot.json")
    syn_imp = commands.add_parser("synapse-import", help="import an authorized AI chat export (ChatGPT/Claude JSON or ZIP, JSONL, Markdown) into Synapse SQLite")
    syn_imp.add_argument("--db", default="var/synapse.sqlite3")
    syn_imp.add_argument("--input", required=True)
    syn_srch = commands.add_parser("synapse-search", help="search preserved Synapse conversation records")
    syn_srch.add_argument("--db", default="var/synapse.sqlite3")
    syn_srch.add_argument("--query", required=True)
    syn_srch.add_argument("--adapter")
    syn_srch.add_argument("--role")
    syn_srch.add_argument("--limit", type=int, default=20)
    syn_exp = commands.add_parser("synapse-export", help="export a redacted, provenance-cited synapse.context_packet.v1 packet")
    syn_exp.add_argument("--db", default="var/synapse.sqlite3")
    syn_exp.add_argument("--query", required=True)
    syn_exp.add_argument("--budget", type=int, default=2000)
    syn_exp.add_argument("--limit", type=int, default=12)
    syn_exp.add_argument("--adapter")
    syn_exp.add_argument("--role")
    syn_exp.add_argument("--format", choices=("json", "markdown"), default="json")
    syn_exp.add_argument("--output")
    syn_exp.add_argument("--no-redact", action="store_true")
    syn_stat = commands.add_parser("synapse-stats", help="show Synapse local store counts and FTS5 status")
    syn_stat.add_argument("--db", default="var/synapse.sqlite3")
    reconcile = commands.add_parser("fleet-reconcile", help="reconcile repos.toml against org.yaml tier targets and per-repo manifests")
    reconcile.add_argument("--repos", default="repos.toml")
    reconcile.add_argument("--org", default="org.yaml")
    reconcile.add_argument("--manifests", default="repos")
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


def _response_cache(args, suffix: str = ".http-cache.sqlite3") -> ResponseCache | None:
    """Build the ETag cache used by GitHub discovery.

    Kept next to the registry database so a warm run is fast and spends no API
    quota on unchanged pages. ``--no-cache`` disables it entirely.
    """
    if getattr(args, "no_cache", False):
        return None
    base = Path(args.db).expanduser().resolve(strict=False)
    return ResponseCache(path=str(base) + suffix)


def _blob_cache(args) -> BlobCache | None:
    """Content-addressed blob cache for repository inspection.

    Git blobs are immutable, so a tree SHA seen before needs no HTTP request.
    ``--no-cache`` disables it.
    """
    if getattr(args, "no_cache", False):
        return None
    base = Path(args.db).expanduser().resolve(strict=False)
    return BlobCache(path=str(base) + ".blob-cache.sqlite3")


def _discover_github(args) -> int:
    token = os.environ.get(args.token_env, "")
    if not token.strip():
        raise ValueError(f"required token environment variable is not set: {args.token_env}")
    cache = _response_cache(args)
    client = GitHubReadOnlyClient(
        token, set(args.allow) if args.allow else None, max_pages=args.max_pages,
        timeout=args.timeout, cache=cache,
        max_workers=getattr(args, "jobs", 4) or 4,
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
    except ProviderError as exc:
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
    client = GitHubReadOnlyClient(token, {full_name}, timeout=args.timeout,
                                   cache=_response_cache(args),
                                   blob_cache=_blob_cache(args))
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


def _aware_datetime(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed


def _grant_create(args) -> int:
    row = _find_repository(args.registry_db, args.repository)
    resource_id = str(row["provider_resource_id"])
    grant_id = PortfolioWorkflowStore(args.workflow_db).grant_access(
        agent_id=args.agent_id, resource_id=resource_id,
        actions=args.action, data_classes=args.data_class,
        expires_at=_aware_datetime(args.expires_at, "--expires-at"),
        owner_id=args.owner_id,
    )
    print(json.dumps({"grant_id": grant_id, "agent_id": args.agent_id,
                      "repository": args.repository, "resource_id": resource_id,
                      "actions": sorted(set(args.action)),
                      "data_classes": sorted(set(args.data_class)),
                      "expires_at": args.expires_at}, indent=2))
    return 0


def _task_create(args) -> int:
    registry_path = Path(args.registry_db).expanduser()
    workflow_path = Path(args.workflow_db).expanduser()
    if registry_path.resolve() == workflow_path.resolve():
        raise ValueError("registry and workflow databases must be separate files")
    store = PortfolioWorkflowStore(workflow_path)
    targets: dict[str, str] = {}
    native_of: dict[str, str] = {}
    names = set()
    for name in args.target:
        if name.casefold() in names:
            raise ValueError(f"duplicate task target: {name}")
        names.add(name.casefold())
        row = _find_repository(str(registry_path), name)
        native_id = str(row["provider_resource_id"])
        snapshot = store.latest_snapshot("github", native_id)
        if snapshot is None:
            raise ValueError(f"inspect {name} first; no immutable source snapshot exists")
        targets[native_id] = str(snapshot["revision"])
        native_of[name] = native_id
    task_id = store.create_task(
        owner_id=args.owner_id, agent_id=args.agent_id, objective=args.objective,
        targets=targets, acceptance_criteria=args.criteria,
        budget=args.budget, deadline=_aware_datetime(args.deadline, "--deadline"),
    )
    # Pair each requested name with the revision captured for its native ID.
    # Zipping ``args.target`` against ``targets.values()`` relied on dict order
    # rather than the actual key, which could report the wrong revision for a
    # repository. Build the fan-out by explicit key lookup and fail closed.
    resolved = []
    for name in args.target:
        native_id = native_of[name]
        resolved.append({"repository": name, "revision": targets[native_id]})
    print(json.dumps({"task_id": task_id, "status": "queued", "agent_id": args.agent_id,
                      "targets": resolved,
                      "acceptance_criteria": args.criteria, "budget": args.budget,
                      "deadline": args.deadline}, indent=2))
    return 0


def _proposal_create(args) -> int:
    patch_path = Path(args.patch_file).expanduser()
    try:
        patch = json.loads(patch_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read proposal patch JSON: {exc}") from exc
    if not isinstance(patch, dict) or any(
        not isinstance(path, str) or not isinstance(content, str)
        for path, content in patch.items()
    ):
        raise ValueError("patch file must be a JSON object mapping file paths to text")
    proposal_id, digest = PortfolioWorkflowStore(args.workflow_db).submit_proposal(
        task_id=args.task_id, agent_id=args.agent_id, resource_id=args.resource_id,
        base_revision=args.base_revision, patch=patch,
    )
    print(json.dumps({
        "proposal_id": proposal_id, "digest": digest, "status": "pending",
        "approval_required": True, "external_write_performed": False,
    }, indent=2))
    return 0


def _proposal_approve(args) -> int:
    PortfolioWorkflowStore(args.workflow_db).approve_proposal(
        proposal_id=args.proposal_id, owner_id=args.owner_id,
        expected_digest=args.digest, ttl_seconds=args.ttl_seconds,
    )
    print(json.dumps({
        "proposal_id": args.proposal_id, "status": "approved",
        "digest": args.digest, "approval_ttl_seconds": args.ttl_seconds,
        "external_write_performed": False,
    }, indent=2))
    return 0


def _proposal_publish(args) -> int:
    if args.confirm != "PUBLISH APPROVED PROPOSAL":
        raise ValueError('publishing requires --confirm "PUBLISH APPROVED PROPOSAL"')
    token = os.environ.get(args.token_env, "").strip()
    if not token:
        raise ValueError(f"required token environment variable is not set: {args.token_env}")
    registry_path = Path(args.registry_db).expanduser()
    workflow_path = Path(args.workflow_db).expanduser()
    if registry_path.resolve() == workflow_path.resolve():
        raise ValueError("registry and workflow databases must be separate files")
    repositories: dict[str, str] = {}
    for row in _repository_rows(str(registry_path)):
        full_name = row["metadata"].get("full_name")
        resource_id = str(row["provider_resource_id"])
        if isinstance(full_name, str) and full_name:
            if resource_id in repositories and repositories[resource_id] != full_name:
                raise ValueError("ambiguous repository resource ID in local registry")
            repositories[resource_id] = full_name
    if not repositories:
        raise ValueError("no GitHub repositories are available in the local registry")
    store = PortfolioWorkflowStore(workflow_path)
    adapter = GitHubPullRequestAdapter(token, repositories)
    result = adapter.publish_approved_proposal(
        store, args.proposal_id, title=args.title, body=args.body, draft=True,
    )
    print(json.dumps(result, indent=2))
    return 0


# Resource types the portfolio views treat as a manageable repository. A local
# scan produces one `directory_root` for the selected project plus per-entry
# observations; only the root is a portfolio level entity. Filtering on GitHub
# alone hid every locally discovered project from `repos-list`, `context` and
# `repos-show`.
_REPOSITORY_RESOURCE_TYPES = {"repository", "directory_root"}


def _repository_rows(db_path: str) -> list[dict[str, object]]:
    return [row for row in ProviderRegistry(db_path).list_resources()
            if row["resource_type"] in _REPOSITORY_RESOURCE_TYPES]


def _repository_aliases(row: dict[str, object]) -> set[str]:
    """Return the case-folded identifiers a user may type for this resource.

    GitHub resources are addressed as ``OWNER/REPO`` (stored in
    ``metadata.full_name``); local resources are addressed by their display
    name, optionally qualified as ``localfs/NAME``. Supporting both keeps the
    same commands usable across providers without guessing.
    """
    aliases = {str(row.get("display_name") or "").casefold()}
    metadata = row.get("metadata") or {}
    if isinstance(metadata, dict) and metadata.get("full_name"):
        aliases.add(str(metadata["full_name"]).casefold())
    provider = str(row.get("provider") or "")
    if provider:
        aliases.add(f"{provider}/{str(row.get('display_name') or '').casefold()}")
    aliases.discard("")
    return aliases


def _find_repository(db_path: str, name: str) -> dict[str, object]:
    target = name.casefold().strip()
    if not target:
        raise ValueError("repository name is required")
    matches = [row for row in _repository_rows(db_path)
               if target in _repository_aliases(row)]
    if not matches:
        raise ValueError(f"repository is not present in the local inventory: {name}")
    if len(matches) != 1:
        # Never guess between two providers that reuse a display name.
        candidates = sorted(f"{m['provider']}/{m['display_name']}" for m in matches)
        raise ValueError(
            f"repository identity is ambiguous: {name}; qualify one of "
            + ", ".join(candidates)
        )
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
        # Settings.from_env() was previously defined and tested but never used,
        # so ODP_LOG_LEVEL and ODP_ENV had no effect at runtime. Apply them here:
        # logging is configured once, before any command runs.
        settings = Settings.from_env()
        configure_logging(settings.log_level)
    except ODPError as exc:
        print(f"odp: {exc}", file=sys.stderr)
        return 2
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
        if args.command == "grant-create":
            return _grant_create(args)
        if args.command == "grant-revoke":
            PortfolioWorkflowStore(args.workflow_db).revoke_access(
                args.grant_id, args.owner_id
            )
            print(json.dumps({"grant_id": args.grant_id, "revoked": True}, indent=2))
            return 0
        if args.command == "task-create":
            return _task_create(args)
        if args.command == "task-list":
            result = PortfolioWorkflowStore(args.workflow_db).list_tasks(
                args.owner_id, status=args.status, limit=args.limit
            )
            print(json.dumps({"count": len(result), "tasks": result}, indent=2))
            return 0
        if args.command == "task-show":
            result = PortfolioWorkflowStore(args.workflow_db).get_task(
                args.task_id, args.owner_id
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "task-transition":
            result = PortfolioWorkflowStore(args.workflow_db).transition_task(
                args.task_id, args.owner_id, expected_version=args.expected_version,
                status=args.status,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "proposal-create":
            return _proposal_create(args)
        if args.command == "proposal-approve":
            return _proposal_approve(args)
        if args.command == "proposal-publish":
            return _proposal_publish(args)
        if args.command in ("shell", "terminal"):
            from odp_core.terminal import run_terminal
            return run_terminal(
                registry_db=args.registry_db,
                workflow_db=args.workflow_db,
                owner=args.owner,
                actor=args.actor,
            )
        if args.command == "analyze":
            from odp_core.repo_analyzer import analyze_local_repository
            report = analyze_local_repository(args.path, max_files=args.max_files)
            print(json.dumps(report.to_dict(), indent=2))
            return 0
        if args.command == "audit-repo":
            from odp_core.repo_analyzer import audit_repository_readiness
            print(json.dumps(audit_repository_readiness(args.path), indent=2))
            return 0
        if args.command == "portfolio-summary":
            from odp_core.repo_analyzer import portfolio_summary
            print(json.dumps(portfolio_summary(args.db), indent=2))
            return 0
        if args.command == "convert-deb":
            import importlib.util
            from odp_core.debconvert import build_arch_package, record_receipt
            spec = importlib.util.spec_from_file_location(
                "odp_analyze_deb", Path(__file__).resolve().parent.parent.parent / "tools" / "analyze_deb.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            result = build_arch_package(
                args.deb, args.out, mode=args.mode, package_name=args.name,
                version=args.version, deb_analyze=module.analyze)
            record_receipt(args.receipt_db, result, actor=os.environ.get("ODP_ACTOR", "cli"))
            print(json.dumps(result.to_dict(), indent=2))
            unresolved = result.dependencies.unresolved
            return 4 if unresolved else 0
        if args.command == "converter-serve":
            from odp_core.converter_web import serve_converter
            if args.enable:
                # Convenience flag for personal local use. It only skips the
                # environment switch; authentication is still enforced by
                # serve_converter (a generated password on loopback).
                os.environ["ODP_CONVERTER_ENABLED"] = "1"
            return serve_converter(out_dir=args.out, receipts_db=args.receipt_db,
                                   host=args.host, port=args.port)
        if args.command == "serve":
            from odp_core.server import serve_portfolio
            return serve_portfolio(registry_db=args.db, host=args.host, port=args.port,
                                   auth_token=os.environ.get("ODP_SERVER_TOKEN"))
        if args.command == "lease-acquire":
            from odp_core.fleet_ops import LeaseManager
            res = LeaseManager(args.workflow_db).acquire_lease(
                args.resource_id, args.holder, ttl_seconds=args.ttl_seconds
            )
            print(json.dumps(res, indent=2))
            return 0 if res["acquired"] else 2
        if args.command == "lease-release":
            from odp_core.fleet_ops import LeaseManager
            released = LeaseManager(args.workflow_db).release_lease(args.resource_id, args.holder)
            print(json.dumps({"released": released}, indent=2))
            return 0
        if args.command == "lease-list":
            from odp_core.fleet_ops import LeaseManager
            print(json.dumps({"leases": LeaseManager(args.workflow_db).list_active_leases()}, indent=2))
            return 0
        if args.command == "template-canary":
            from odp_core.fleet_ops import apply_template_canary
            print(json.dumps(apply_template_canary(args.repo, args.template, dry_run=not args.apply), indent=2))
            return 0
        if args.command == "attention":
            from odp_core.fleet_ops import daily_attention_queue
            print(json.dumps(daily_attention_queue(args.db, local_paths=args.local_path), indent=2))
            return 0
        if args.command == "dep-graph":
            from odp_core.vision_ops import build_dependency_graph
            print(json.dumps(build_dependency_graph(args.local_path), indent=2))
            return 0
        if args.command == "launch-project":
            from odp_core.vision_ops import launch_project
            print(json.dumps(launch_project(args.dir, args.name, template_dir=args.template), indent=2))
            return 0
        if args.command == "weekly-digest":
            from odp_core.vision_ops import weekly_shipped_digest
            print(json.dumps(weekly_shipped_digest(args.registry_db, args.workflow_db, days=args.days), indent=2))
            return 0
        if args.command == "cleanup-suggest":
            from odp_core.vision_ops import cleanup_suggestions
            print(json.dumps(cleanup_suggestions(args.local_path), indent=2))
            return 0
        if args.command == "link-external":
            from odp_core.vision_ops import ExternalLinkStore
            res = ExternalLinkStore(args.workflow_db).link(
                args.resource_id, args.system, args.external_id, args.title
            )
            print(json.dumps(res, indent=2))
            return 0
        if args.command == "export-snapshot":
            from odp_core.repo_analyzer import export_portfolio_snapshot
            print(json.dumps(export_portfolio_snapshot(args.db, args.out), indent=2))
            return 0
        if args.command == "synapse-import":
            from odp_core.synapse import SynapseStore, import_payload
            source, convs, msgs = import_payload(args.input)
            result = SynapseStore(args.db).ingest(source, convs, msgs)
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "synapse-search":
            from odp_core.synapse import SynapseStore
            hits = SynapseStore(args.db).search(
                args.query, adapter=args.adapter, role=args.role, limit=args.limit
            )
            print(json.dumps({"query": args.query, "count": len(hits), "hits": hits}, indent=2))
            return 0
        if args.command == "synapse-export":
            from odp_core.synapse import SynapseStore, build_context_packet, render_packet_markdown
            packet = build_context_packet(
                SynapseStore(args.db),
                args.query,
                token_budget=args.budget,
                limit=args.limit,
                adapter=args.adapter,
                role=args.role,
                redact_secrets=not args.no_redact,
            )
            rendered = (
                render_packet_markdown(packet)
                if args.format == "markdown"
                else json.dumps(packet, indent=2) + "\n"
            )
            if args.output:
                out_path = Path(args.output)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(rendered, encoding="utf-8")
            else:
                print(rendered, end="")
            return 0
        if args.command == "synapse-stats":
            from odp_core.synapse import SynapseStore
            print(json.dumps(SynapseStore(args.db).stats(), indent=2))
            return 0
        if args.command == "fleet-reconcile":
            from odp_core.portfolio_manifest import reconcile_portfolio
            print(json.dumps(reconcile_portfolio(args.repos, args.org, args.manifests), indent=2))
            return 0
    except (ODPError, ValueError, FileExistsError, OSError) as exc:
        # Single CLI boundary. ValueError covers caller-input validation across
        # modules; ODPError covers every expected platform failure (policy,
        # provider, storage, operations, workflow). Unexpected exceptions keep
        # propagating so defects stay visible instead of being masked as exit 2.
        log_event("cli.command_failed", level="ERROR", outcome="failed",
                  reason_code=type(exc).__name__, command=getattr(args, "command", None),
                  detail=str(exc))
        print(f"odp: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
