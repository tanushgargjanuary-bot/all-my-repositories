# Central Repository and Agent Operations Hub

A private, provider-independent control plane for the owner's software repositories and authorised AI agents.

The goal is to make this repository the central place to:
- inventory all authorised repositories;
- understand each project's purpose, architecture, dependencies and health;
- preserve technical decisions and project history;
- generate current context packets for new AI agents;
- register agents and grant scoped repository access;
- delegate, inspect, approve and verify work across repositories;
- audit every controlled action.

**Current reality:** This repository can build a local, read-only inventory of GitHub
repositories visible to a credential you configure, then list, search, summarise and
inspect it, and it can record scoped agent grants, approvals and an audit trail. The
state of the last live scan is recorded in [Project Status](docs/PROJECT_STATUS.md)
rather than here, because it changes independently of the code. Discovery does not link
those repositories to this GitHub repository, enable account-wide control, or
automatically synchronize future changes.

## Architecture rule

The hub is the control plane. GitHub, GitLab and other target systems remain the source of truth for their own code and operational data. The hub stores stable resource identities, observations, derived knowledge, tasks, policy decisions and evidence.

Agents do not receive broad provider credentials. Registration does not grant permission. Every action must be scoped to an agent, resource, action and task. Writes require deterministic policy and approval.

See [Central Hub Model](docs/CENTRAL_HUB_MODEL.md).

## Current implementation

- Deterministic local policy and durable SQLite grants, approvals and audit records.
- Code-defined approval exemptions: a grant can opt in to a safe read, never exempt a
  high-risk action from approval (see [ADR 0007](docs/decisions/0007-code-defined-approval-exemptions.md)).
- `odp init` / `odp config` / `odp sync-security` for a first-run that works, and
  `odp consistency` for cross-store drift detection.
- GitHub connection-status check, read-only default-branch protection preflight, and metadata discovery for all accessible repositories or an optional allowlist.
- Local portfolio list, detail, search and summary commands, plus bounded bulk inspection that writes source-linked agent context packets.
- Metadata-based Markdown context packet generation.
- Provider-neutral discovery contracts, GitHub/local adapters and a versioned SQLite registry.
- Bounded metadata-only local filesystem discovery.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local CLI for discovery, portfolio list/search/export, persistent scan history and completeness reporting, health checks, backups, verification, restore, consistency and operator-verified action resolution.

**Important:** The GitHub CLI login (if used) is separate from any ChatGPT or Arena connection. It authorizes this local CLI to make read-only GitHub API requests using the configured credential. Discovery is an explicit action, not an automatic connection: the recorded inventory reflects one completed scan, and future repositories are not added automatically.

## Portfolio quick start

Install GitHub CLI (`gh`) and authenticate with `gh auth login`, or provide a token via `ODP_GITHUB_TOKEN`. Then, from this repository:

```bash
odp config          # show the effective environment, limits and database paths
odp init            # create every local store the commands below expect
odp github-status
odp check-branch-protection --repo OWNER/REPOSITORY
odp discover-github
odp repos-list
odp portfolio-summary
odp repos-show OWNER/REPOSITORY
odp context OWNER/REPOSITORY --output ./contexts/OWNER-REPOSITORY.md
odp inspect-portfolio --limit 5
```

`check-branch-protection` verifies the default branch's classic review, status-check and
force-push/deletion rules using read-only API calls. It never enables or authorizes writes;
GitHub may require repository `Administration: read` permission to show the settings.

`inspect-portfolio` reads selected README and configuration files at pinned revisions, redacts known secret patterns, and creates evidence-linked JSON context packets in `./data/contexts/`. Use `--limit 100` to inspect up to 100 indexed repositories in one run; nothing is executed. The packets help agents understand projects, but repository text remains untrusted input.

By default, data is stored in `./data/portfolio.sqlite3` and scan history in `./data/workflows.sqlite3`. Set `ODP_DATA_DIR` to choose another data directory, or use `--db` and `--workflow-db` to override paths. `discover-github --allow OWNER/REPOSITORY` narrows the scan; without it, the CLI requests all repositories visible to that GitHub credential. The API calls are read-only. This does not clone code, change GitHub repositories, or give this project account-wide control. On POSIX systems, the CLI creates local data files with owner-only permissions.

```bash
odp scans-list
odp scan-status
odp repos-export --format csv --output ./exports/inventory.csv
```

A partial scan reports warnings and must not be treated as a complete inventory. Only a complete scan reconciles renames; partial scans never infer deletion. Use `odp --help` for command options and [CLI Reference](docs/CLI_REFERENCE.md) for details.

Once the inventory exists, register its resources in the security store so that grants
can reference them. Registration is not authorisation: resources are registered
**inactive**, and an inactive resource denies every task until an owner activates it.

```bash
odp sync-security               # register inventory resources (inactive)
odp sync-security --activate    # explicit operator decision to allow grants to match
odp consistency                 # verify the stores agree; exits non-zero on drift
```

## Install and test

```bash
python -m pip install -e ".[dev]"    # dev extra: ruff, mypy, coverage, hypothesis
odp --help
make check                           # formatting, lint, strict typing, coverage floors
```

`make check` runs the same gates as CI. See [Getting Started](docs/GETTING_STARTED.md)
and [Contributing](CONTRIBUTING.md).

## New-agent handoff

For a new agent, start with:
1. [Canonical continuation context](docs/CONTINUATION_CONTEXT.md)
2. [Central hub model](docs/CENTRAL_HUB_MODEL.md)
3. [Copy-ready startup prompt](docs/NEXT_AGENT_PROMPT.md)
4. [Agent operating protocol](docs/AGENT_OPERATING_PROTOCOL.md)
5. [AI handoff](docs/AI_HANDOFF.md)
6. [Implementation audit](docs/IMPLEMENTATION_AUDIT.md)
7. [Next agent execution plan](docs/NEXT_AGENT_PLAN.md)

Use [Session State Template](docs/SESSION_STATE_TEMPLATE.md) for substantial work and [Work Log](docs/WORK_LOG.md) for durable milestones. These files preserve project context. They do not transfer credentials, connected-app permissions or local machine state.

## Operations quick start

Paths below come from `ODP_DATA_DIR` (default `./data`) and are created by `odp init`.
Every operational command defaults to those paths, so the flags are only needed when
pointing at a different store.

```bash
odp health --db security=data/security.sqlite3 --db registry=data/portfolio.sqlite3
odp backup --db security=data/security.sqlite3 --db registry=data/portfolio.sqlite3 --output backups/snapshot-001
odp verify-backup backups/snapshot-001
odp restore backups/snapshot-001 --output recovery/snapshot-001
odp consistency
odp resolve-action --action-id ACTION --outcome succeeded --observed-revision SHA --evidence "provider record" --operator-id local-admin
```

Protect operational databases and backups with OS permissions and encrypted storage.

## Security boundary

Authentication must come from a trusted host interface. The host must map verified sessions to owner or agent identities. Never accept roles or actor IDs from agent request fields. Agents do not receive provider credentials.

The current execution contract is not a production sandbox. Adapter deadlines are cooperative. SQLite locks coordinate one host only. Do not connect production write credentials until authentication, key management, sandboxing, recovery and provider-side idempotency are implemented and reviewed.
