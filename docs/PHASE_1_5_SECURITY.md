# Phase 1.5 — Durable Security Foundation

## Implemented
- SQLite-backed task grants and approval records.
- Canonical JSON request digests using SHA-256.
- HMAC-SHA-256 approval signatures with keys supplied by a trusted host.
- Exact binding to task, authenticated actor ID, resource, action, payload, cost and expiry.
- Atomic single-use approval consumption using SQLite `BEGIN IMMEDIATE`.
- Append-oriented audit records with a SHA-256 hash chain and integrity verification.
- Restart, tampering, payload-change, wrong-key, expiry and concurrent replay tests.

## Trust boundary
The host application must authenticate the caller and pass the actor ID from that authenticated identity. An arbitrary caller-supplied actor ID is not authentication. This package does not implement login, OAuth, GitHub App identity, hardware-backed keys or key rotation. The trusted host must protect approval keys and supply only approved approver IDs.

## Operational boundary
SQLite is supported for one host and local process coordination. It is not a distributed database or a tamper-proof external audit service. A local administrator who can rewrite the database and application files can also rewrite the hash chain. Export or anchor audit checkpoints to a separately controlled system before treating them as non-repudiable evidence.

The database, WAL files and backups contain sensitive operational data. Protect them with restrictive filesystem permissions, encrypted storage and tested backups. Do not put the database in Git.

## Not enabled
- No external write executor.
- No production credentials or secrets manager.
- No authentication provider.
- No key-management service or key rotation.
- No distributed locking or multi-host guarantee.
- No production deployment.

The legacy in-memory policy engine remains a development/test component. External adapters must use the durable authorizer or an equivalent enforced boundary before any state-changing operation.


## Resource classification authority
The durable authorizer reads resource classification and active state from the trusted security store. It does not accept classification from the action caller. The host must populate and maintain these resource records from a trusted registry process. Unknown and inactive resources are denied.
