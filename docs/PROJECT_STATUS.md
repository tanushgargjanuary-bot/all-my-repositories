# Project Status

**Status:** Phase 2 complete; project intelligence is next  
**Last reviewed:** 2026-11-10  
**Default branch:** main  
**Repository visibility:** Private (verified from GitHub metadata)

## Implemented
- Governance, architecture and operating policies.
- Python 3.11+ technical foundation and deterministic deny-by-default policy core.
- SQLite-backed grants and approval records.
- Canonical request digests and HMAC-bound approvals.
- Atomic single-use approval consumption.
- Hash-chained audit records with integrity verification.
- Read-only GitHub repository metadata discovery with an explicit allowlist.
- SQLite resource registry with stable provider IDs, observation provenance, visibility classification and freshness.
- Bounded pagination and partial-result reporting.
- Unit tests and read-only CI with pinned actions.

## Security boundaries
- Host authentication is not implemented. The host must derive actor IDs from a trusted identity provider.
- HMAC key protection and rotation remain host responsibilities.
- SQLite supports a single host, not distributed coordination.
- Local audit hash chains are not immutable against privileged administrators.
- GitHub token permissions must be least-privilege and verified by the owner.
- All discovered resources remain disabled. No source code is mirrored.
- No external write executor, production credentials, agent runtime or production deployment exists.

## Current next work
Phase 3: project intelligence and evidence-backed project profiles. Profiles must distinguish verified facts, observations, inferences, unknowns and outdated information.

## Status vocabulary
- Implemented: code or configuration exists and has passed the stated checks.
- Documented: a policy or design is recorded but software does not enforce it.
- Planned: accepted future work.
- Blocked: requires an external action or unresolved decision.
- Not started: no implementation exists.

**Documentation is not enforcement.** A written policy does not create a technical security boundary until code and configuration enforce it.
