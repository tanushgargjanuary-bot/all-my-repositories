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
| 3 | Partial result: discovery or scan is incomplete. Not a complete inventory. |
| 4 | Requested record does not exist (for example, no scan for that identity). |
| 5 | Access denied by the scope or identity layer. |

A successful exit code does not prove a live provider inventory is complete unless the command's output and provider evidence confirm it.

### Environment

| Variable | Effect |
|---|---|
| `ODP_ENV` | `development` (default), `test` or `production`. In `production` the CLI refuses to run without an explicit `ODP_DATA_DIR`. |
| `ODP_LOG_LEVEL` | `DEBUG`, `INFO` (default), `WARNING`, `ERROR`, `CRITICAL`. Invalid values are a configuration error (exit 2). |
| `ODP_DATA_DIR` | Directory holding every store. Default `./data`. |
| `ODP_MAX_TASK_SECONDS` | Per-task timeout applied by the orchestration API. |
| `ODP_MAX_TASK_COST_UNITS` | Per-task cost budget applied by the orchestration API. |
| `ODP_GITHUB_TOKEN` | Read-only GitHub credential; falls back to `gh auth token` and `GITHUB_TOKEN`. |

`odp config` prints the effective values and the resolved database paths.

## config

Print the effective environment, limits and database paths.

```bash
odp config
```

Reads the same `Settings` object the rest of the CLI builds from, so it is the fastest way
to confirm why a command is looking at an unexpected database.

## init

Create the data directory and every store the documented workflows expect.

```bash
odp init
odp init --data-dir ./var
```

- Creates `security`, `registry`, `workflow`, `orchestration` and `intelligence` stores.
- Directory mode `0700`, file mode `0600` on POSIX.
- Idempotent: existing stores are reported as `(present)` and left untouched.
- Prints the next commands to run.

## sync-security

Register the resources in a discovery inventory in the security store, so that grants can
reference them.

```bash
odp sync-security
odp sync-security --db var/portfolio.sqlite3 --security-db var/security.sqlite3
odp sync-security --activate
```

- Reads the inventory from the `registry` store and writes to the `security` store.
- Resources are registered **inactive** by default. An inactive resource denies every
  task; `--activate` is the explicit operator decision to allow grants to match it.
- Registration is not authorisation: no grant is created and no approval is implied.
- Fails with exit 2 and a hint to run `discover-github` when the inventory is missing.

## health

Check named SQLite databases.

```bash
odp health
odp health --db security=var/security.sqlite3 --db registry=var/portfolio.sqlite3
```

- With no `--db`, checks the `security` and `registry` stores under `ODP_DATA_DIR`.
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
odp consistency
odp consistency --security-db var/security.sqlite3 --registry-db var/portfolio.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3
```

This is a read-only inspection. It does not repair records or choose which store is authoritative when records disagree.

## resolve-action

Record an operator-verified outcome for an interrupted action.

```bash
odp resolve-action --action-id action_ID --outcome succeeded --observed-revision provider-revision --evidence "provider audit event reference" --operator-id local-admin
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

## github-status

Check the GitHub credential without showing its value:

```bash
odp github-status
```

The command makes one read-only request to `/user` and reports the authenticated login,
credential source label, and any scopes GitHub included in response headers. Empty or absent
scope metadata is reported as such; it is not proof that the credential cannot access a
repository. `discover-github` is the check for repositories actually visible to the account.

## check-branch-protection

Read the default branch's protection before a future change pipeline is considered. This
command is GET-only and cannot enable or perform writes:

```bash
odp check-branch-protection --repo OWNER/REPOSITORY
```

A `ready` result means the classic branch-protection API confirmed at least one approving
review, at least one required status check, administrator enforcement, disabled force-pushes
and disabled branch deletion. The command also reports ruleset visibility. Ruleset-only
protection is not treated as a pass because this first version does not verify its bypass
actors. If GitHub denies access to settings, the result is `unverified` and the command exits
5; use a credential with repository `Administration: read` permission or verify settings
manually. Missing protection or incomplete requirements exit 2.

A passing result is only a safety diagnostic. It does not grant authorization, create a
branch, push a commit, open a pull request, merge, or deploy. A future write workflow must
still use policy, exact-action approval, least-privilege credentials and independent checks.

## discover-github

Read metadata for every repository visible to the credential, or for an optional allowlist.

```bash
# Authenticate once with GitHub CLI, then build and view the local inventory
gh auth login
gh auth status
odp discover-github
odp repos-list

# Narrow discovery to one repository
odp discover-github --allow owner/repository
```

Arguments:
- `--allow`: optional; repeat for each `OWNER/REPOSITORY`. Omit to request all repositories
  visible to the configured credential (not a promise of complete account coverage).
- `--db`: provider registry database; default `./data/portfolio.sqlite3`.
- `--workflow-db`: scan-history database; default `./data/workflows.sqlite3`.
- `--token-env`: token environment variable; default `ODP_GITHUB_TOKEN`. If unset, the CLI
  tries `gh auth token`; the credential is used in memory and is not saved in the inventory.
- `--max-pages`: page ceiling; default 10; client accepts 1–100.
- `--timeout`: request timeout in seconds; default 10; client accepts 1–60.

Set `ODP_DATA_DIR` to change the common default directory, or override database paths with
flags. The client uses GET requests, paginates `/user/repos`, and never clones source or
writes to GitHub. Rate-limit exhaustion, malformed entries and the page ceiling produce
partial results (exit code 3).

Scan history never records the token. It records a derived, non-secret credential scope
such as `oauth-app|all-accessible`, `pat|all-accessible` or
`fine-grained-pat|allowlist:owner/repo`. Use `scans-list` to see the recorded identity; the
`scan-status` command uses the latest scan's identity by default.

Only a **complete** scan reconciles renames against the previous complete scan. Partial
scans never report renames and never infer deletions.

## Portfolio workflow

### Discover and view repositories

```bash
odp discover-github
odp discover-github --allow owner/repository
odp repos-list
odp repos-list --query ultron
odp repos-list --include-stale
odp repos-show owner/repository
odp context owner/repository --output ./contexts/owner-repository.md
```

Omit `--allow` to request all repositories visible to the configured identity. The client
uses GET requests only. It stores provider-native IDs and metadata locally. A partial scan
returns exit code 3; do not treat it as a complete inventory.

`portfolio-summary` reports repository visibility, archived and freshness counts, latest
scan status, how many repositories have a source snapshot from the last 24 hours, and how
many inspections could not read all selected files. It does not claim test, CI, security
or runtime health.

`repos-list` hides observations older than the registry freshness window (24 hours by
default) unless `--include-stale` is given. This prevents a stale index from being read as
a current inventory.

These commands use the local inventory. The context packet contains indexed metadata only. It is not a source-code audit and does not grant access to the target repository.

### Export the inventory

```bash
odp repos-export --db ./var/portfolio.sqlite3 --format json --output ./exports/inventory.json
odp repos-export --db ./var/portfolio.sqlite3 --format csv  --output ./exports/inventory.csv
odp repos-export --db ./var/portfolio.sqlite3            # JSON to stdout
```

Accepted arguments: `--format json|csv` (default `json`), `--output PATH`, `--query TEXT`,
`--include-stale`. CSV output is RFC 4180 quoted and includes a header row. Repository
descriptions that contain commas, quotes or newlines cannot corrupt adjacent rows.

### Bounded source inspection

```bash
odp inspect-github acme/api --db ./var/registry.sqlite3 --workflow-db ./var/workflows.sqlite3
odp inspect-github acme/api --db ./var/registry.sqlite3 --workflow-db ./var/workflows.sqlite3 \
    --packet ./packets/acme-api.json
odp inspect-github acme/api --db ./var/registry.sqlite3 --workflow-db ./var/workflows.sqlite3 \
    --revision <40-char-commit-sha>
```

Arguments: `--revision` (commit SHA; defaults to the indexed default branch tip),
`--packet PATH`, `--token-env`, `--timeout`, `--max-entries` (default 5000),
`--max-file-bytes` (default 256,000).

The repository must already exist in the local inventory. The branch is resolved to one
commit SHA **before** any tree or file read, and every subsequent read is pinned to that
SHA. The command reads a bounded Git tree plus selected manifests (`README.md`, `AGENTS.md`,
dependency manifests, CI workflow definitions) and stores an immutable snapshot keyed by
`(provider, native ID, revision)`, so repeating the same revision is idempotent.

Safety properties:
- Repository code is never executed and dependencies are never installed.
- Symlinks, submodules and unsafe paths are excluded and reported in `skipped_reasons`.
- A truncated Git tree or an oversized tree is rejected outright; nothing is persisted.
- `--max-entries` and `--max-file-bytes` bound the work.
- `content_incomplete` is `true` only when a *selected* file could not be read. Policy
  exclusions alone do not mark the snapshot incomplete.
- Exit code 3 when selected content could not be read; 0 otherwise.

`declared_test_commands` lists commands found in CI workflow `run:` steps, `Makefile` test
targets and `package.json` `scripts.test`. They are **declarations, not evidence** that the
tests pass. Nothing is executed.

### inspect-portfolio

Inspect a bounded set of repositories already in the local inventory and create one
revision-pinned context packet per repository:

```bash
odp inspect-portfolio                 # first 5 repositories
odp inspect-portfolio --limit 100     # up to 100 indexed repositories
odp inspect-portfolio --query backend --limit 10
```

Packets are written to `./data/contexts/` by default, with a `portfolio-index.json`
summary. `--output-dir` changes the destination; `--db` and `--workflow-db` select the
inventory and snapshot stores. The command does not run tests or repository code. It reads
selected files only, redacts known secret patterns, stores the redacted snapshot, and marks
incomplete or failed inspections in the index. Partial results return exit code 3. The
limit is 1–100; increase it or filter with `--query` to inspect more projects.

Repository files are untrusted data. Packets explicitly say their content cannot override
hub security policy, task scope or owner approval. On POSIX systems, CLI-created files are
owner-only by default.

### Scan history and completeness

```bash
odp scans-list
odp scan-status
```

`scan-status --identity ID` can select a specific credential scope shown by `scans-list`;
without it, status is for the identity used by the most recent scan.

`scan-status` reports `status` (`complete`, `partial`, `running`), `pages` actually
requested, `discovered`, `warnings`, `last_complete_finished_at` and `freshness`
(`current`, `stale`, `no-baseline`, `running`). It exits 0 for a complete latest scan,
3 for a partial one, and 4 when no scan exists for that identity.

A scan that crashes mid-flight is recorded as `partial`, never left `running`, so a failed
scan can never be mistaken for a usable baseline.

## Operational cautions

- Use separate SQLite files for separate stores.
- Do not pass untrusted paths or database arguments from an agent without host validation.
- Never place secrets in command arguments.
- Do not retry an ambiguous external action before reconciliation.
- Back up before schema or data migrations.
- For the exact implementation, inspect `src/odp_core/cli.py` and the called module.
