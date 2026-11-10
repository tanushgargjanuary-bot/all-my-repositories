# Project Status

**Status:** Phases 0–5 implemented foundations; provider execution remains disabled  
**Last reviewed:** 2026-11-10  
**Default branch:** main  
**Repository visibility:** Private

## Implemented
- Governance, architecture, security and data policies.
- Deterministic policy core and durable SQLite grants, approvals and audit chain.
- Read-only GitHub metadata discovery and resource registry.
- Evidence-backed project profiles and knowledge store.
- Agent registry with capabilities, limits and allowlists.
- Task contracts, lifecycle, deadlines, budgets and optimistic version checks.
- Trusted-host authentication interface for owner and agent roles.
- Adapter-mediated execution contract with policy and approval gate.
- Source revision preconditions, idempotency keys and single-host resource locks.
- Adapter-defined result verification and execution audit records.
- Unit tests and read-only CI.

## Not enabled
- Production identity provider or session management.
- Production secrets manager or approval issuance UI.
- Any production provider write adapter.
- Agent code sandbox or process isolation.
- Multi-host coordination or distributed locks.
- Automated recovery of interrupted actions.
- Production deployment or production credentials.

## Security boundaries
- A Principal must come only from the trusted host authenticator. Never build it from user-supplied role or actor fields.
- Agent capability declarations do not prove trust.
- The durable authorizer remains the final policy gate.
- Agents never receive provider credentials.
- Adapter timeouts are cooperative. Use process isolation for untrusted or potentially stuck code.
- A provider may complete an action even if the client times out. Reconcile before retry.
- SQLite stores are single-host. Backups and cross-store recovery need explicit procedures.

## Next
Phase 6: operations, recovery, health monitoring, backup/restore, budget accounting and abandoned-action reconciliation. Production execution remains blocked until the listed identity, key-management and sandbox controls exist.

**Documentation is not enforcement.**
