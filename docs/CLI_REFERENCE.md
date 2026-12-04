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
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3 --workflow-db var/portfolio.sqlite3.workflow.sqlite3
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


## Portfolio inspection and orchestration

### Inspect a repository at one immutable commit

```bash
odp inspect-github OWNER/REPOSITORY --db ./var/portfolio.sqlite3 \
  --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --packet ./contexts/OWNER-REPOSITORY.json
odp scan-history --db ./var/portfolio.sqlite3.workflow.sqlite3
``

The inspection command resolves or accepts a full commit SHA, reads bounded source metadata and selected files, stores an immutable snapshot, and optionally emits an evidence-linked context packet. It does not execute repository code.

### Grant, task and proposal commands

```bash
odp grant-create --registry-db ./var/portfolio.sqlite3 \
  --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --owner-id local-owner --agent-id agent-1 --repository OWNER/REPOSITORY \
  --action local_analysis --action create_draft --action modify_external \
  --data-class internal --expires-at 2026-12-04T18:00:00+05:30

odp task-create --registry-db ./var/portfolio.sqlite3 \
  --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --owner-id local-owner --agent-id agent-1 --objective "Improve the repository" \
  --target OWNER/REPOSITORY --criteria "Tests pass" \
  --deadline 2026-12-04T17:00:00+05:30

odp task-list --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 --owner-id local-owner
odp task-show TASK_ID --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 --owner-id local-owner
odp task-transition TASK_ID --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --owner-id local-owner --expected-version 1 --status running
odp grant-revoke --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --owner-id local-owner --grant-id GRANT_ID
```

A task can only target repositories with an existing immutable source snapshot. The task stores the snapshot revision, not a moving branch name.

Create a JSON patch file mapping safe relative paths to complete new file contents. Then submit it:

```bash
odp proposal-create --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --task-id TASK_ID --agent-id agent-1 --resource-id RESOURCE_ID \
  --base-revision FULL_COMMIT_SHA --patch-file ./patch.json
```

Review the proposal digest and patch before approving the exact digest:

```bash
odp proposal-approve --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --proposal-id PROPOSAL_ID --owner-id local-owner --digest SHA256_DIGEST
```

### Publish an approved proposal as a GitHub draft PR

The publisher uses a separate write token. A fine-grained token needs Contents: read/write and Pull requests: read/write on only the intended repositories. Metadata read is implicit. Never put the token in command arguments, files or chat.

```bash
read -s ODP_GITHUB_WRITE_TOKEN
export ODP_GITHUB_WRITE_TOKEN
odp proposal-publish --registry-db ./var/portfolio.sqlite3 \
  --workflow-db ./var/portfolio.sqlite3.workflow.sqlite3 \
  --proposal-id PROPOSAL_ID --title "Describe the change" \
  --body "Explain the change and verification." \
  --confirm "PUBLISH APPROVED PROPOSAL"
unset ODP_GITHUB_WRITE_TOKEN
```

The publisher creates a commit whose parent is the approved base SHA, creates a new unique branch, and opens a draft PR. It does not write to the default branch, force-update an existing branch or merge a PR. A changed base revision blocks publication. If an external request has an uncertain outcome, the proposal enters `reconciliation_required`; do not retry blindly.

**Trust boundary:** the CLI's `--owner-id` is a local label, not cryptographic authentication. This workflow is for a trusted single-user local environment only. Do not expose it as a multi-user service. Production deployment still requires trusted host authentication, protected secret storage, isolated execution, provider-operation recovery and stronger audit protection. The SQLite audit chain is not immutable against a privileged database administrator.


The optional `--workflow-db` flag adds read-only checks for portfolio scan items, source snapshots, grants, task targets and proposal base revisions against the provider-neutral registry. It reports drift only; it never repairs, migrates or deletes records.


## Read-only agent context packets

`odp inspect-github OWNER/REPOSITORY --db var/registry.sqlite3 --packet ./context.json` writes a versioned packet pinned to one immutable commit. It includes bounded static project signals, inspected manifests, test paths, declared CI/test commands, setup hints and hashes for inspected files.

- Test commands are extracted from inspected workflow declarations and package scripts. They are not executed.
- Setup hints are inferred from manifest/lockfile presence. Dependencies are not installed.
- CI workflow files are configuration evidence only. Live workflow status is not queried.
- The packet grants no repository access, credentials or write authority.
