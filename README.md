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

**Current reality:** The repository contains Python and SQLite foundations. It is not yet a complete central control plane. Full account-wide GitHub inventory, portfolio intelligence, context packet generation and end-to-end agent delegation remain incomplete.

## Architecture rule

The hub is the control plane. GitHub, GitLab and other target systems remain the source of truth for their own code and operational data. The hub stores stable resource identities, observations, derived knowledge, tasks, policy decisions and evidence.

Agents do not receive broad provider credentials. Registration does not grant permission. Every action must be scoped to an agent, resource, action and task. Writes require deterministic policy and approval.

See [Central Hub Model](docs/CENTRAL_HUB_MODEL.md).

## Current implementation

- Deterministic local policy and durable SQLite grants, approvals and audit records.
- Read-only GitHub metadata discovery for all accessible repositories or an optional allowlist.
- Local portfolio list, detail and search commands.
- Metadata-based Markdown context packet generation.
- Provider-neutral discovery contracts, GitHub/local adapters and a versioned SQLite registry.
- Bounded metadata-only local filesystem discovery.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local CLI for discovery, portfolio list/search/export, persistent scan history and completeness reporting, health checks, backups, verification, restore, consistency and operator-verified action resolution.

**Important:** No live account-wide GitHub inventory scan is recorded. The application does not inherit ChatGPT's GitHub connection. It needs its own runtime credential. The current GitHub client filters results through an explicit allowlist.

## Portfolio MVP quick start

```bash
# Set a read-only GitHub token in your shell environment first.
odp discover-github --db ./var/portfolio.sqlite3
odp repos-list --db ./var/portfolio.sqlite3
odp repos-show OWNER/REPOSITORY --db ./var/portfolio.sqlite3
odp context OWNER/REPOSITORY --db ./var/portfolio.sqlite3 --output ./contexts/OWNER-REPOSITORY.md

# Scan history, completeness and export
odp scans-list  --workflow-db ./var/workflows.sqlite3
odp scan-status --workflow-db ./var/workflows.sqlite3 --identity pat|all-accessible --db ./var/portfolio.sqlite3
odp repos-export --db ./var/portfolio.sqlite3 --format csv --output ./exports/inventory.csv
```

Add `--workflow-db ./var/workflows.sqlite3` to `discover-github` to record scan history.
`scan-status` reports whether the latest scan was complete and how fresh the inventory is.
A partial scan never reconciles renames and never infers deletion.

A scan that hits a page or rate limit returns partial status. Review the JSON warnings. Do not treat a partial scan as a complete account inventory.

## Install and test

```bash
python -m pip install -e .
odp --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

See [Getting Started](docs/GETTING_STARTED.md).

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

```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/snapshot-001
odp verify-backup backups/snapshot-001
odp restore backups/snapshot-001 --output recovery/snapshot-001
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3
```

Protect operational databases and backups with OS permissions and encrypted storage.

## Security boundary

Authentication must come from a trusted host interface. The host must map verified sessions to owner or agent identities. Never accept roles or actor IDs from agent request fields. Agents do not receive provider credentials.

The current execution contract is not a production sandbox. Adapter deadlines are cooperative. SQLite locks coordinate one host only. Do not connect production write credentials until authentication, key management, sandboxing, recovery and provider-side idempotency are implemented and reviewed.
