# Personal Digital Operations Platform — Core

A private, provider-independent core for secure resource discovery, project intelligence and controlled operations.

## Implemented
- Deterministic, deny-by-default policy core and durable SQLite approvals/audit.
- Read-only GitHub metadata discovery and evidence-backed resource registry.
- Evidence-backed project profiles and structured knowledge.
- Agent registry, task contracts, resource/action allowlists and controlled execution foundations.
- Local operator CLI for SQLite health checks, verified backups, backup verification and non-destructive restore.

## Install and test
```bash
python -m pip install -e .
odp --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Operations quick start
```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/snapshot-001
odp verify-backup backups/snapshot-001
odp restore backups/snapshot-001 --output recovery/snapshot-001
```

List each database explicitly. Backups contain sensitive operational data. Protect them with OS permissions and encrypted storage. Restore creates a new directory. It does not replace live databases.

## Agent and execution security
Authentication is supplied by a trusted host interface. The host must map verified sessions to owner or agent roles. Never accept roles or actor IDs from agent request fields. Agents do not receive provider credentials.

The execution contract has no production provider adapter. It is not a sandbox. Adapter deadlines are cooperative. SQLite locks coordinate one host only. An interrupted external action needs reconciliation before retry.

See [Phases 4 and 5](docs/PHASE_4_5_ORCHESTRATION.md), [Phases 6 and 7](docs/PHASE_6_7_OPERATIONS_AND_INTERFACES.md), and [Security](docs/SECURITY.md) for limits and prerequisites. Do not connect production write credentials until authentication, key management, sandboxing, recovery and provider-side idempotency are implemented and reviewed.
