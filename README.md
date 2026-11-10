# Personal Digital Operations Platform — Core

A private, provider-independent core for secure resource discovery, project intelligence and controlled operations.

## Implemented
- Deterministic, deny-by-default policy core and durable SQLite approvals/audit.
- Read-only GitHub metadata discovery and evidence-backed resource registry.
- Evidence-backed project profiles and structured knowledge.
- Agent registry, task contracts, resource/action allowlists and task lifecycle.
- Controlled adapter execution contract with policy checks, approval, idempotency,
  revision preconditions, resource locks, verification and audit.

## Run tests
```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Agent and execution security
Authentication is supplied by a trusted host interface. The host must map verified
sessions to owner or agent roles. Never accept roles or actor IDs from agent request
fields. Agents do not receive provider credentials.

The execution contract has no production provider adapter. It is not a sandbox.
Adapter deadlines are cooperative. SQLite locks coordinate one host only. An
interrupted external action needs reconciliation before retry.

See [Phases 4 and 5](docs/PHASE_4_5_ORCHESTRATION.md) for limits and prerequisites.
Do not connect production write credentials until authentication, key management,
sandboxing, recovery and provider-side idempotency are implemented and reviewed.
