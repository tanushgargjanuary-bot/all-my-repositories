# Personal Digital Operations Platform — Core

A private, provider-independent core for secure resource discovery, project intelligence and controlled operations.

## Implemented
- Deterministic, deny-by-default policy core and durable SQLite approvals/audit.
- Read-only GitHub metadata discovery and evidence-backed resource registry.
- Provider-neutral discovery contracts and versioned SQLite resource observations.
- Read-only local filesystem and GitHub adapters.
- Evidence-backed project profiles and structured knowledge.
- Agent registry, task contracts, resource/action allowlists and controlled execution foundations.
- Local operator CLI for SQLite health checks, verified backups, backup verification, non-destructive restore, cross-store consistency inspection and operator-verified action resolution.

## Install and test
```bash
python -m pip install -e .
odp --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

The provider-neutral registry uses a separate SQLite file. Do not point it at an existing operational database. Local filesystem discovery requires an explicit root and collects metadata only. Protect the registry because paths and metadata can be sensitive.

## Operations quick start
```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/snapshot-001
odp verify-backup backups/snapshot-001
odp restore backups/snapshot-001 --output recovery/snapshot-001
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3
```

List each database explicitly. Backups contain sensitive operational data. Protect them with OS permissions and encrypted storage. Restore creates a new directory. It does not replace live databases.

## Agent and execution security
Authentication is supplied by a trusted host interface. The host must map verified sessions to owner or agent roles. Never accept roles or actor IDs from agent request fields. Agents do not receive provider credentials.

The execution contract has no production provider adapter. It is not a sandbox. Adapter deadlines are cooperative. SQLite locks coordinate one host only. An interrupted external action needs reconciliation before retry.

See [AI handoff and continuation context](docs/AI_HANDOFF.md), [Phase 8 integrations](docs/PHASE_8_INTEGRATIONS.md), [Phases 4 and 5](docs/PHASE_4_5_ORCHESTRATION.md), [Phases 6 and 7](docs/PHASE_6_7_OPERATIONS_AND_INTERFACES.md), and [Security](docs/SECURITY.md) for limits and prerequisites. Do not connect production write credentials until authentication, key management, sandboxing, recovery and provider-side idempotency are implemented and reviewed.

<!-- CodeRabbit review trigger -->
