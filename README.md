# Personal Digital Operations Platform — Core

A private, provider-independent core for secure digital resource discovery, project intelligence and operations.

## Implemented
- Deterministic, deny-by-default policy core.
- Durable SQLite grants and approval records.
- Canonical request digests and HMAC-bound, exact-request approvals.
- Atomic single-use approval consumption.
- Hash-chained audit events with integrity verification.
- Read-only GitHub metadata discovery with explicit allowlists and bounded pagination.
- Resource registry with stable identity, provenance, visibility and freshness.
- Evidence-backed project profiles with explicit claim states.
- SQLite knowledge records for decisions, investigations, lessons and failures.
- Typed project relationships.
- Standard-library tests and minimal read-only GitHub Actions CI.

## Run tests
```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Project intelligence
Profiles use registry snapshots. Direct metadata claims link to source URL, observation
time and payload hash. Missing facts stay unknown. Stale observations are outdated.
Repository metadata does not prove project purpose, architecture, test health or security
health. See [Phase 3 documentation](docs/PHASE_3_INTELLIGENCE.md).

## Safe discovery requirements
Provide a fine-grained GitHub token at runtime. Grant read-only Metadata permission only.
Limit token access to exact repositories in the explicit allowlist. The adapter uses GET
requests only. It does not clone source code or write to GitHub.

## Security boundaries
This is not a production authorization service.
- The host must authenticate callers and derive actor IDs from a trusted identity provider.
- Knowledge creator fields are attribution, not authentication.
- The host must protect and rotate HMAC approval keys.
- SQLite is for one host. It does not provide distributed coordination.
- A local audit hash chain detects edits but is not immutable against a privileged administrator.
- Discovery is metadata-only. It does not enable mirroring, synchronisation or write access.
- No agent runtime, external write executor, secret manager or production deployment exists.

Do not connect production write credentials or enable autonomous external actions.
