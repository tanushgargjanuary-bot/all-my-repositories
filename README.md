# Personal Digital Operations Platform — Core

A private, provider-independent core for secure digital resource discovery and operations.

## Implemented

- Deterministic, deny-by-default policy core.
- Durable SQLite grants and approval records.
- Canonical request digests and HMAC-bound, exact-request approvals.
- Atomic single-use approval consumption.
- Hash-chained audit events with integrity verification.
- Read-only GitHub repository metadata discovery.
- Explicit repository allowlists and bounded pagination.
- Resource registry with stable provider identity, provenance, visibility and freshness.
- Private resources classified as confidential. All discovered resources remain disabled.
- Standard-library tests and minimal read-only GitHub Actions CI.

## Run tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Safe discovery requirements

Provide a fine-grained GitHub token at runtime. Grant read-only Metadata permission only. Limit token access to the exact repositories in the explicit allowlist. The adapter uses GET requests only. It does not clone source code or write to GitHub.

## Security boundaries

This is not a production authorization service.

- The host must authenticate the caller and derive actor IDs from a trusted identity provider.
- The host must protect and rotate HMAC approval keys.
- SQLite is for one host. It does not provide distributed coordination.
- A local audit hash chain detects edits but is not immutable against a privileged administrator. Anchor audit checkpoints elsewhere for stronger assurance.
- Discovery is metadata-only. It does not enable mirroring, synchronisation or write access.
- No agent runtime, external write executor, secret manager or production deployment exists.

Do not connect production write credentials or enable autonomous external actions.
