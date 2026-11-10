# Roadmap

This roadmap is capability-gated. Dates are not promises. Do not skip a gate because a demo works once.

## Phase 0 — Governance and foundation
- [x] Define vision, architecture, security, data and agent policies.
- [x] Establish repository documentation and agent operating rules.
- Exit: explicit scope, no enabled source sync or autonomous write authority.

## Phase 1 — Technical skeleton
- [x] Python 3.11+ package, configuration, models, policy core, tests and CI.
- [ ] Formal schema versioning and migration management.
- Exit: reproducible tests and safe initial policy contracts.

## Phase 1.5 — Durable security
- [x] SQLite grants and approvals.
- [x] Canonical request digests and HMAC-bound approvals.
- [x] Atomic single-use approval consumption.
- [x] Hash-chained audit ledger and integrity verification.
- [ ] Authenticated identity-provider integration and protected key management.
- [ ] External audit checkpoint anchoring.
- Exit: durable single-host policy state; host authentication and key protection remain external.

## Phase 2 — Resource registry and discovery
- [x] Stable GitHub resource identity and GET-only metadata discovery.
- [x] Explicit repository allowlist, provenance, timestamps and classification.
- [x] Bounded pagination and partial-result reporting.
- [ ] CLI and refresh workflow.
- [ ] Additional providers after adapter contract tests.
- Exit: evidence-backed metadata inventory with no write access.

## Phase 3 — Project intelligence and knowledge
- [x] Evidence-backed project profiles and claim states.
- [x] Knowledge entries and typed relationships.
- [x] Stale and future-observation rules.
- [ ] Authenticated author identity, relationship endpoint validation and schema migrations.
- [ ] Source-tree, dependency, CI and test-health analyzers.
- Exit: profiles trace to observations; unsupported claims remain unknown.

## Phase 4 — Agent registry and task management
- [x] Register agents, capabilities, limits and reliability fields.
- [x] Define task contracts and lifecycle.
- [x] Add resource/action allowlists and owner-controlled cancellation.
- [x] Bind durable grants to assigned agent identities.
- [ ] Production identity-provider integration and per-agent concurrency enforcement.
- Exit: tasks cannot exceed registered agent scope. Production identity remains a prerequisite.

## Phase 5 — Controlled execution foundations
- [x] Add explicit adapter registration and policy-mediated actions.
- [x] Add exact-request approval checks, idempotency and source revision preconditions.
- [x] Add single-host resource locks and adapter verification.
- [x] Record execution outcomes in audit.
- [ ] Process/container sandbox, hard execution limits and abandoned-action recovery.
- [ ] Provider-side idempotency and disposable-resource integration tests.
- Exit: local adapter contract is testable. External writes remain disabled until security prerequisites pass.

## Phase 6 — Operations and recovery
- [ ] Add backups and tested restore procedures.
- [ ] Add health monitoring and alerts.
- [ ] Add cost and usage budgets.
- [ ] Add retention and deletion workflows.
- [ ] Reconcile interrupted actions and cross-store consistency.
- Exit: critical data can be restored and failures are visible.

## Phase 7 — Automation and interfaces
- [ ] Add manual CLI workflows.
- [ ] Add a versioned API only when needed.
- [ ] Add scheduling after manual workflows are reliable.
- [ ] Add a dashboard only when reliable data and use cases exist.
- Exit: automation is bounded, observable and easy to stop.

## Phase 8 — Expand integrations
- [ ] Add providers based on actual use cases.
- [ ] Require adapter contract and security tests.
- [ ] Measure reliability and maintenance cost.
- Exit: providers can be added or removed without core redesign.

## First release boundary
Governance, tested policy foundations and read-only resource inventory. No mirroring, production agents, production provider writes or distributed infrastructure.
