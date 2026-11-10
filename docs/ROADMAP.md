# Roadmap

This roadmap is capability-gated. Dates are not promises. Do not skip a gate because a demo works once.

## Phase 0 — Governance and foundation
- [x] Confirm private repository visibility.
- [x] Define vision, architecture, security, data and agent policies.
- [x] Record initial architecture decisions and project status.
- [x] Establish repository documentation and agent operating rules.
- Exit: explicit scope, no enabled source sync, no autonomous write authority.

## Phase 1 — Technical skeleton
- [x] Select Python 3.11+ and standard-library-first packaging.
- [x] Define initial core package and policy boundaries.
- [x] Add validated configuration, typed models and errors.
- [x] Add unit tests and CI with read-only permissions and pinned actions.
- [ ] Add formal schema versioning and migration management.
- Exit: reproducible local tests and safe initial policy contracts.

## Phase 1.5 — Durable security
- [x] Persist task grants and approvals in SQLite.
- [x] Canonicalise request payloads and bind approvals with HMAC.
- [x] Consume approvals atomically and prevent replay after restart.
- [x] Add a hash-chained audit ledger and integrity verification.
- [x] Test concurrency, expiry, mismatch, tampering and restart behaviour.
- [ ] Add authenticated identity-provider integration and protected key management.
- [ ] Anchor audit checkpoints outside the local database.
- Exit: durable single-host policy state; host authentication and key protection remain external requirements.

## Phase 2 — Resource registry and discovery
- [x] Define stable GitHub resource identity.
- [x] Implement GET-only GitHub metadata discovery.
- [x] Require an explicit repository allowlist.
- [x] Record provenance, timestamps, freshness and visibility.
- [x] Detect canonical URL identity collisions.
- [x] Bound pagination and report rate-limit/partial results.
- [ ] Add operator-facing CLI and refresh workflow.
- [ ] Add more providers only after adapter contract tests.
- Exit: evidence-backed, metadata-only inventory with no write access.

## Phase 3 — Project intelligence and knowledge
- [x] Generate project profiles from registry evidence.
- [x] Separate verified, observed, inferred, unknown and outdated claims.
- [x] Link observed claims to source, timestamp and payload hash.
- [x] Record decisions, investigations, lessons and failures.
- [x] Record typed project relationships.
- [x] Apply stale and future-observation rules.
- [ ] Add authenticated author identity and relationship endpoint validation.
- [ ] Add schema migrations, retention and knowledge search.
- [ ] Add source-tree, dependency, CI and test-health analyzers.
- Exit: profiles trace to source observations; unsupported claims remain unknown.

## Phase 4 — Agent registry and task management
- [ ] Register agents, capabilities, limits and reliability.
- [ ] Define task contracts and lifecycle.
- [ ] Add per-task isolation and resource allowlists.
- [ ] Add policy checks, approvals and audit records.
- Exit: no agent can exceed its declared task permissions.

## Phase 5 — Controlled execution
- [ ] Add adapter-mediated actions.
- [ ] Add independent verification and conflict checks.
- [ ] Test cancellation, timeouts, retries and partial failure.
- [ ] Pilot low-risk operations in disposable resources.
- Exit: approved actions are traceable and recoverable.

## Phase 6 — Operations and recovery
- [ ] Add backups and tested restore procedures.
- [ ] Add health monitoring and alerts.
- [ ] Add cost and usage budgets.
- [ ] Add retention and deletion workflows.
- Exit: critical data can be restored and failures are visible.

## Phase 7 — Automation and interfaces
- [ ] Add manual workflows before scheduled workflows.
- [ ] Add a CLI with machine-readable output.
- [ ] Add scheduling only after manual workflows are reliable.
- [ ] Add a dashboard only when reliable data and use cases exist.
- Exit: automation is bounded, observable and easy to stop.

## Phase 8 — Expand integrations
- [ ] Add providers based on actual use cases.
- [ ] Require adapter contract and security tests.
- [ ] Measure provider reliability and maintenance cost.
- [ ] Keep integrations optional and replaceable.
- Exit: providers can be added or removed without core redesign.

## First release boundary
Governance, tested policy foundations and read-only resource inventory. No repository mirroring, autonomous agents, production deployment, automatic merges, large dashboard or distributed infrastructure.
