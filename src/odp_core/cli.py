"""Operator CLI. Commands are local and read-only except explicit backup/restore."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .operations import (OperationsError, create_backup, health_check, restore_backup, verify_backup, consistency_check, resolve_interrupted_action)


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
    return parser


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
    except (ValueError, FileExistsError, OperationsError, OSError) as exc:
        print(f"odp: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
