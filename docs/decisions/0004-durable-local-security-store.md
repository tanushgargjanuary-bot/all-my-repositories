# ADR 0004: Durable local security state

## Context
The first policy engine stored grants and consumed approvals in process memory. Restarting the process reset replay state and removed operational records.

## Decision
Use SQLite for local grants, approvals and append-oriented audit events. Consume approvals inside an immediate transaction. Bind approval signatures to a canonical request digest and explicit expiry. Use HMAC-SHA-256 with keys supplied by the trusted host.

## Consequences
- Restart persistence and atomic single-use approval consumption are supported on one host.
- The host must authenticate identities and protect signing keys.
- SQLite is not a distributed lock service.
- A local hash chain detects changes but is not an independently protected audit anchor.
- No external action executor is authorised by this decision.
