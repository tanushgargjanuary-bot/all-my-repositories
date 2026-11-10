# Project Status

**Status:** Phase 3 implemented; pending CI and merge gates  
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
- Read-only GitHub metadata discovery with an explicit allowlist.
- SQLite resource registry with stable provider IDs, provenance, classification and freshness.
- Evidence-backed project profiles with explicit claim states and unknowns.
- SQLite knowledge entries for decisions, investigations, lessons and failures.
- Typed project relationships.
- Unit tests and read-only CI with pinned actions.

## Security boundaries
- Host authentication is not implemented. The host must derive actor IDs from a trusted identity provider.
- Knowledge creator fields are attribution, not authentication.
- HMAC key protection and rotation remain host responsibilities.
- SQLite supports a single host, not distributed coordination.
- Local audit hash chains are not immutable against privileged administrators.
- GitHub token permissions must be least-privilege and verified by the owner.
- All discovered resources remain disabled. No source code is mirrored.
- No external write executor, production credentials, agent runtime or production deployment exists.

## Phase 3 limits
- Profiles consume registry snapshots; they do not refresh GitHub data.
- No source-code, dependency, CI, test or security scanning exists.
- No LLM-generated claims are accepted.
- Profile snapshots must be rebuilt after discovery refresh.
- Relationship endpoints are not checked against the resource registry.
- Knowledge editing, deletion, retention, migrations, search and multi-host support are not implemented.

## Current next work
Phase 4: agent registry and task management. Host authentication remains a hard
prerequisite for trusted agent identity and execution.

## Status vocabulary
- Implemented: code or configuration exists and has passed the stated checks.
- Documented: a policy or design is recorded but software does not enforce it.
- Planned: accepted future work.
- Blocked: requires an external action or unresolved decision.
- Not started: no implementation exists.

**Documentation is not enforcement.**
