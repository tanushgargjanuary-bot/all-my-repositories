# Personal Digital Operations Platform — Core

A private, provider-independent personal operations platform. The current repository contains local Python foundations and a CLI. It is not yet a complete hosted product or an automatically connected inventory of the owner's accounts.

## Current implementation

- Deterministic local policy and durable SQLite grants, approvals and audit records.
- Read-only GitHub metadata discovery with an explicit repository allowlist.
- Provider-neutral discovery contracts, GitHub/local adapters and a versioned SQLite registry.
- Bounded metadata-only local filesystem discovery.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local CLI for discovery, health checks, backups, verification, restore, consistency inspection and operator-verified action resolution.

**Important:** No live account-wide GitHub inventory scan is recorded. The application does not inherit ChatGPT's GitHub connection. It needs its own runtime credential. The current GitHub client filters results through an explicit allowlist.

## Install and test

```bash
python -m pip install -e .
odp --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

See [Getting Started](docs/GETTING_STARTED.md) for platform-specific setup.

## New-agent handoff

For a new AI coding agent, start with [the canonical continuation context](docs/CONTINUATION_CONTEXT.md) and the [copy-ready startup prompt](docs/NEXT_AGENT_PROMPT.md). Follow the [agent operating protocol](docs/AGENT_OPERATING_PROTOCOL.md). Use the [session state template](docs/SESSION_STATE_TEMPLATE.md) for substantial work. The [work log](docs/WORK_LOG.md) records durable milestones.

These files preserve explicit project context. They do not transfer credentials, connected-app permissions, local machine state or the exact prior chat transcript.

## Documentation

Start with the [documentation index](docs/DOCUMENTATION_INDEX.md). For another AI agent, read these first:

1. [Canonical continuation context](docs/CONTINUATION_CONTEXT.md)
2. [Agent operating protocol](docs/AGENT_OPERATING_PROTOCOL.md)
3. [Copy-ready startup prompt](docs/NEXT_AGENT_PROMPT.md)
4. [AI handoff](docs/AI_HANDOFF.md)
5. [Product specification and acceptance criteria](docs/PRODUCT_SPEC.md)
6. [Implementation audit](docs/IMPLEMENTATION_AUDIT.md)
7. [Next agent execution plan](docs/NEXT_AGENT_PLAN.md)
8. [Development workflow](docs/DEVELOPMENT_WORKFLOW.md)
9. [Project status](docs/PROJECT_STATUS.md)

Operational references:
- [CLI reference](docs/CLI_REFERENCE.md)
- [Testing and CI](docs/TESTING_AND_CI.md)
- [Data model](docs/DATA_MODEL.md)
- [Integration development](docs/INTEGRATION_DEVELOPMENT.md)
- [Security threat model](docs/THREAT_MODEL.md)

## Operations quick start

```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/snapshot-001
odp verify-backup backups/snapshot-001
odp restore backups/snapshot-001 --output recovery/snapshot-001
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3
```

List each database explicitly. Backups contain sensitive operational data. Protect them with OS permissions and encrypted storage. Restore creates a new directory. It does not replace live databases.

## Security boundary

Authentication is supplied by a trusted host interface. The host must map verified sessions to owner or agent roles. Never accept roles or actor IDs from agent request fields. Agents do not receive provider credentials.

The execution contract has no production provider adapter. It is not a sandbox. Adapter deadlines are cooperative. SQLite locks coordinate one host only. An interrupted external action needs reconciliation before retry.

Do not connect production write credentials until authentication, key management, sandboxing, recovery and provider-side idempotency are implemented and reviewed.
