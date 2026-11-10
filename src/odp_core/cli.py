"""Operator CLI. External discovery is read-only and requires explicit scope."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from .github_discovery import DiscoveryError, GitHubReadOnlyClient
from .operations import (OperationsError, create_backup, health_check, restore_backup,
                         verify_backup, consistency_check, resolve_interrupted_action)
from .provider_registry import ProviderRegistry
from .provider_contracts import validate_adapter_batch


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

    github = commands.add_parser("discover-github", help="read allowlisted GitHub repository metadata")
    github.add_argument("--allow", action="append", required=True, metavar="OWNER/REPOSITORY")
    github.add_argument("--db", required=True, help="separate provider registry SQLite file")
    github.add_argument("--token-env", default="ODP_GITHUB_TOKEN",
                        help="environment variable containing a least-privilege token")
    github.add_argument("--max-pages", type=int, default=10)
    github.add_argument("--timeout", type=int, default=10)
    return parser


def _discover_local(args) -> int:
    root = Path(args.root).expanduser().resolve(strict=True)
    db_path = Path(args.db).expanduser().resolve(strict=False)
    if db_path == root or root in db_path.parents:
        raise ValueError("provider registry database must be outside the scanned root")
    adapter = LocalFilesystemDiscoveryAdapter(
        root, max_depth=args.max_depth, max_entries=args.max_entries
    )
    batch = validate_adapter_batch(adapter, adapter.discover())
    ids = ProviderRegistry(db_path).record_batch_atomic(batch.observations)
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
        token, set(args.allow), max_pages=args.max_pages, timeout=args.timeout
    )
    adapter = GitHubDiscoveryAdapter(client)
    batch = validate_adapter_batch(adapter, adapter.discover())
    ids = ProviderRegistry(args.db).record_batch_atomic(batch.observations)
    print(json.dumps({
        "provider": "github", "resources_recorded": len(ids),
        "partial": batch.partial, "warnings": list(batch.warnings),
        "registry": str(Path(args.db)),
    }, indent=2))
    return 3 if batch.partial else 0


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
    except (ValueError, FileExistsError, OperationsError, DiscoveryError, OSError) as exc:
        print(f"odp: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
