# Project Status

**Status:** Local foundations for Phases 0–7 implemented; hosted operations and production execution remain disabled  
**Last reviewed:** 2026-11-10  
**Default branch:** main  
**Repository visibility:** Private

## Implemented
- Governance, architecture, security and data policies.
- Deterministic policy core and durable SQLite grants, approvals and audit chain.
- Read-only GitHub metadata discovery and resource registry.
- Evidence-backed project profiles and knowledge store.
- Agent registry, task contracts and controlled execution foundations.
- SQLite health checks and verified online backups.
- Backup manifests with SHA-256 checksums and non-destructive restore.\n- Cross-store consistency inspection and explicit operator-verified action reconciliation.
- Local operator CLI with JSON output and stable exit codes.

## Not enabled
- Production identity provider or session management.
- Production secrets manager or approval issuance UI.
- Any production provider write adapter.
- Agent code sandbox or process isolation.
- Multi-host coordination or distributed locks.
- Automated provider-state reconciliation. Operator verification is required; no blind retry is allowed.
- Remote backup, retention automation or alert delivery.
- Network API, scheduler, background worker or dashboard.
- Production deployment or production credentials.

## Security boundaries
- A Principal must come only from the trusted host authenticator. Never build it from user-supplied role or actor fields.
- Agent capability declarations do not prove trust.
- The durable authorizer remains the final policy gate.
- Agents never receive provider credentials.
- Adapter timeouts are cooperative. Use process isolation for untrusted or potentially stuck code.
- A provider may complete an action even if the client times out. Reconcile before retry.
- SQLite stores are single-host. Protect database files and backups with OS permissions and encrypted storage.
- CLI commands run with local OS permissions. Do not expose the CLI as a network service.
- Restore creates a new directory and does not replace live databases.

## Next
Phase 8: add integrations only for demonstrated use cases. Before production execution, complete trusted authentication, key management, sandboxing, provider-side idempotency, reconciliation and disposable-resource integration tests.

**Documentation is not enforcement.**
