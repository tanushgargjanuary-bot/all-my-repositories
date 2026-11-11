# CLI Reference

This document reflects the command parser in `src/odp_core/cli.py`. Re-check that file if the CLI changes.

## General

```bash
odp --help
odp COMMAND --help
```

The CLI emits JSON for operational results. Errors are written to stderr with the `odp:` prefix.

### Exit codes

| Code | Meaning |
|---:|---|
| 0 | Command completed successfully. |
| 2 | Invalid input, operational error, discovery error or unhealthy result. |
| 3 | Discovery completed with partial results. |

A successful exit code does not prove a live provider inventory is complete unless the command's output and provider evidence confirm it.

## health

Check named SQLite databases.

```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
```

- Repeat `--db` for each database.
- Each value must use `NAME=PATH`.
- Database names must be unique and non-empty.
- Returns 0 when the health result is healthy; otherwise 2.

## backup

Create verified SQLite snapshots.

```bash
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/snapshot-001
```

- Every database must be listed explicitly.
- The output directory must be selected by the operator.
- The command creates the backup and verifies it.
- Protect the output as sensitive data.

## verify-backup

Verify a backup manifest and snapshots.

```bash
odp verify-backup backups/snapshot-001
```

## restore

Restore into a new directory.

```bash
odp restore backups/snapshot-001 --output recovery/snapshot-001
```

- The destination must not already exist.
- Restore does not replace live databases.
- Inspect and validate restored files before any controlled cutover.

## consistency

Inspect cross-store consistency.

```bash
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3
```

This is a read-only inspection. It does not repair records or choose which store is authoritative when records disagree.

## resolve-action

Record an operator-verified outcome for an interrupted action.

```bash
odp resolve-action --security-db var/security.sqlite3 --orchestration-db var/orchestration.sqlite3 --action-id action_ID --outcome succeeded --observed-revision provider-revision --evidence "provider audit event reference" --operator-id local-admin
```

Required fields:
- `--action-id`: exact action identifier.
- `--outcome`: `succeeded` or `failed`.
- `--observed-revision`: provider revision observed by the operator.
- `--evidence`: reference describing the evidence checked.
- `--operator-id`: local audit label.

This command does not contact the provider and does not retry the action. The operator must inspect the provider independently first. The operator ID is not proof of authenticated identity.

## discover-local

Scan one explicitly selected local directory.

```bash
odp discover-local --root ./project --db ./var/provider-registry.sqlite3
odp discover-local --root ./project --db ./var/provider-registry.sqlite3 --max-depth 5 --max-entries 5000
```

Arguments:
- `--root`: required scan root.
- `--db`: required provider registry database.
- `--max-depth`: maximum traversal depth; default 8.
- `--max-entries`: maximum entries; default 10,000.

The registry database must be outside the scanned root. Symlink roots are rejected and nested symlinks are skipped. The scanner collects metadata only. It does not read file contents or execute code. Depth limits and access errors can produce a partial result.

## discover-github

Read metadata for explicitly allowlisted repositories.

```bash
ODP_GITHUB_TOKEN=... odp discover-github --allow owner/repository --db ./var/provider-registry.sqlite3
```

Arguments:
- `--allow`: required; repeat for each `OWNER/REPOSITORY`.
- `--db`: required provider registry database.
- `--token-env`: environment variable name; default `ODP_GITHUB_TOKEN`.
- `--max-pages`: maximum pages; default 10; client accepts 1–100.
- `--timeout`: request timeout in seconds; default 10; client accepts 1–60.

The token must be present in the named environment variable. The client uses GET requests, paginates `/user/repos`, and persists only repositories in the allowlist. It does not clone source or write to GitHub. Rate-limit exhaustion and page limits can produce partial results.

## Portfolio MVP commands

### Full GitHub inventory

```bash
ODP_GITHUB_TOKEN=... odp discover-github --db ./var/portfolio.sqlite3
ODP_GITHUB_TOKEN=... odp discover-github --allow owner/repository --db ./var/portfolio.sqlite3
```

Omit `--allow` to discover all repositories visible to the configured identity. The client uses GET requests only. It stores provider-native IDs and metadata in SQLite. A partial scan returns exit code 3. Do not treat a partial scan as complete.

### List, inspect and generate context

```bash
odp repos-list --db ./var/portfolio.sqlite3
odp repos-list --db ./var/portfolio.sqlite3 --query ultron
odp repos-show owner/repository --db ./var/portfolio.sqlite3
odp context owner/repository --db ./var/portfolio.sqlite3 --output ./contexts/owner-repository.md
```

These commands use the local inventory. The context packet contains indexed metadata only. It is not a source-code audit and does not grant access to the target repository.

## Operational cautions

- Use separate SQLite files for separate stores.
- Do not pass untrusted paths or database arguments from an agent without host validation.
- Never place secrets in command arguments.
- Do not retry an ambiguous external action before reconciliation.
- Back up before schema or data migrations.
- For the exact implementation, inspect `src/odp_core/cli.py` and the called module.


## Python portfolio workflow APIs

These are library APIs in odp_core.portfolio_workflows, not CLI commands yet.

- Immutable source inspection: GitHubReadOnlyClient.inspect_repository(OWNER/REPO, REVISION) reads a recursive Git tree and selected instructions, README, dependency manifests and CI files at one immutable revision. It rejects truncated trees, skips symlinks/submodules, applies entry/file/total-byte limits, and does not execute code. The token needs Contents read permission.
- Scan history: PortfolioWorkflowStore.start_scan, finish_scan and scan_history persist identity labels, status, page count, warnings and stable IDs. Complete scans can report renames. Partial scans never infer deletion. The store is not yet wired into odp discover-github.
- Snapshots and context: store_snapshot, latest_snapshot and build_context_packet preserve source revision, blob SHA, content hashes and unknowns.
- Agent grants and tasks: use PortfolioWorkflowService with an authenticator that returns a trusted principal with subject and roles. Owner role grants/revokes access, creates tasks and approves proposals. Agent role submits proposals for its own task. Grants bind agent, resource, actions, data classes and expiry. Tasks bind exact target revisions and acceptance criteria.
- Workspace: WorkspaceManager.materialise writes bounded UTF-8 proposal files into a task-specific directory. It does not execute code and is not a hardened sandbox.
- Approval/apply: proposal digest binds task, agent, resource, base revision and patch. Approval expires. Apply rechecks grant and current revision. An uncertain adapter outcome enters reconciliation_required. The callback must provide provider-side compare-and-swap. No production GitHub write adapter is included.

Do not expose PortfolioWorkflowStore directly to untrusted callers. The trusted host must authenticate owner and agent identities.
