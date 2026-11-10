# Implementation Status

## Phase 1 — Technical foundation
- Python package, validated configuration, typed models and deterministic deny-by-default policy core.
- Unit tests and minimal read-only CI.

## Phase 1.5 — Durable security
- SQLite grants and approvals.
- Canonical request digest and HMAC approval verification.
- Atomic single-use approval consumption.
- Hash-chained audit ledger with integrity verification.
- Restart, concurrency, expiry, tampering and mismatch tests.

## Phase 2 — Read-only resource discovery
- GET-only GitHub repository metadata client.
- Explicit repository allowlist required before persistence.
- Pagination host validation, bounded page count and rate-limit partial-result reporting.
- SQLite resource registry with stable provider identity.
- Provenance, observation timestamp, payload hash, visibility classification and freshness.
- Private resources classified as confidential. All resources remain disabled.
- No source code import, mirroring or external write operation.

## Phase 3 — Project intelligence and knowledge
- Deterministic profiles from registry snapshots.
- Explicit verified, observed, inferred, unknown and outdated claim states.
- Evidence references include source URL, observation time and payload hash.
- Unsupported purpose, architecture, test health and security health remain unknown.
- SQLite knowledge entries for decisions, investigations, lessons and failures.
- Typed project relationships.
- Tests for provenance, stale/future data, missing facts and relationship rules.
- No source-code scanning, LLM analysis, automatic refresh or provider writes.

## Critical limitations
- Host authentication and approval-key lifecycle remain external responsibilities.
- Knowledge creator fields are attribution, not authentication.
- SQLite supports one host, not distributed coordination.
- The audit hash chain is not immutable against a privileged administrator.
- GitHub token permissions must be configured and verified by the owner.
- No external write executor, production credentials, agent runtime or production deployment exists.
