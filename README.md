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

**Current reality:** The repository now includes bounded GitHub source inspection, versioned evidence packets, persistent scan history, scoped agent grants, task records, local proposal workspaces and an authenticated approval facade. These are local library workflows, not a production control plane.

## Architecture rule

The hub is the control plane. GitHub, GitLab and other target systems remain the source of truth for their own code and operational data. The hub stores stable resource identities, observations, derived knowledge, tasks, policy decisions and evidence.

Agents do not receive broad provider credentials. Registration does not grant permission. Every action must be scoped to an agent, resource, action and task. Writes require deterministic policy and approval.

See [Central Hub Model](docs/CENTRAL_HUB_MODEL.md).

## Current implementation

- Deterministic local policy and durable SQLite grants, approvals and audit records.
- Read-only GitHub metadata discovery for all accessible repositories or an optional allowlist.
- Local portfolio list, detail and search commands.
- Bounded immutable-revision GitHub source inspection and evidence-linked context packets.
- Persistent scan-run history with completeness status and rename detection.
- Scoped agent grants with expiry, revocation and an authenticated service facade.
- Revision-bound task records, safe local proposal workspaces and approval state.
- Provider-neutral discovery contracts, GitHub/local adapters and a versioned SQLite registry.
- Bounded metadata-only local filesystem discovery.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local CLI for discovery, health checks, backups, verification, restore, consistency and operator-verified action resolution.

**Important:** No live account-wide scan has been run by this application. It does not inherit ChatGPT's GitHub connection. It needs its own runtime credential. Source inspection needs Contents read permission. New workflow APIs are Python library interfaces, not CLI commands.

## Portfolio MVP quick start

```bash
# Set a read-only GitHub token in your shell environment first.
odp discover-github --db ./var/portfolio.sqlite3
odp scan-history --db ./var/portfolio.sqlite3.workflow.sqlite3
odp repos-list --db ./var/portfolio.sqlite3
odp repos-show OWNER/REPOSITORY --db ./var/portfolio.sqlite3
odp context OWNER/REPOSITORY --db ./var/portfolio.sqlite3 --output ./contexts/OWNER-REPOSITORY.md
```

A scan that hits a page or rate limit returns partial status. Review the JSON warnings. Do not treat a partial scan as a complete account inventory. Each GitHub scan is recorded in a separate workflow database (by default, the registry path plus `.workflow.sqlite3`). The history stores a one-way credential fingerprint, page count, discovered IDs, status and warnings; it never stores the token. Override the path with `--history-db`. Partial scans never infer deletions.

## Install and test

```bash
python -m pip install -e .
odp --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

See [Getting Started](docs/GETTING_STARTED.md).

## New-agent handoff

For a new agent, start with:
1. [New-agent readiness contract](docs/AGENT_READINESS.md)
2. [Canonical continuation context](docs/CONTINUATION_CONTEXT.md)
3. [Central hub model](docs/CENTRAL_HUB_MODEL.md)
4. [Copy-ready startup prompt](docs/NEXT_AGENT_PROMPT.md)
5. [Agent operating protocol](docs/AGENT_OPERATING_PROTOCOL.md)
6. [AI handoff](docs/AI_HANDOFF.md)
7. [Implementation audit](docs/IMPLEMENTATION_AUDIT.md)
8. [Next agent execution plan](docs/NEXT_AGENT_PLAN.md)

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

The proposal workflow does not include a GitHub write adapter. A host must supply trusted authentication and a provider adapter with compare-and-swap revision enforcement. The local audit chain is not immutable against a privileged database administrator. Do not connect production write credentials until identity, key management, isolation, recovery and provider idempotency are reviewed.
