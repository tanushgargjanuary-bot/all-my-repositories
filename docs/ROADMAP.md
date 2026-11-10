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
- [x] Canonical request digest and HMAC-bound approvals.
- [x] Atomic single-use approval consumption.
- [x] Hash-chained audit ledger and integrity verification.
- [ ] Authenticated identity-provider integration and protected key management.
- [ ] External audit checkpoint anchoring.
- Exit: durable single-host policy state; host authentication and key protection remain external.

## Phase 2 — Resource registry and discovery
- [x] Stable GitHub resource identity and GET-only metadata discovery.
- [x] Explicit repository allowlist, provenance, timestamps and classification.
- [x] Bounded pagination and partial-result reporting.
- [x] CLI and refresh workflow using a separate provider-neutral registry.
- [ ] Additional providers after adapter contract tests.
- Exit: evidence-backed metadata inventory with no write access.

## Phase 3 — Project intelligence and knowledge
- [x] Evidence-backed project profiles and claim states.
- [x] Knowledge entries and typed relationships.
- [ ] Authenticated author identity, relationship endpoint validation and schema migrations.
- [ ] Source-tree, dependency, CI and test-health analyzers.
- Exit: profiles trace to observations; unsupported claims remain unknown.

## Phase 4 — Agent registry and task management
- [x] Register agents, capabilities, limits and reliability fields.
- [x] Define task contracts and lifecycle.
- [x] Add resource/action allowlists and owner-controlled cancellation.
- [x] Bind durable grants to assigned agent identities.
- [ ] Production identity-provider integration and per-agent concurrency enforcement across processes.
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
- [x] Add read-only SQLite health checks.
- [x] Add consistent online backups with checksums and integrity verification.
- [x] Add restore into a new directory without overwriting existing data.
- [x] Read-only cross-store consistency checks for resources, tasks, grants, agents, action records, locks and knowledge references.
- [x] Explicit operator-verified resolution for reconciliation-required actions, with audit records and lock release in one orchestration-store transaction.
- [ ] Remote backup, approved retention/deletion controls and alert delivery.
- Exit: local single-host recovery is inspectable and interrupted actions can be resolved by an operator. Remote backup and alerting remain provider-dependent.

## Phase 7 — Automation and interfaces
- [x] Add local manual CLI workflows for health, backup, verification and restore.
- [x] Add CLI workflows for cross-store inspection and operator-verified action resolution.
- [ ] Add a versioned API when a second client needs it and production authentication is ready.
- [ ] Add scheduling after alert delivery, cancellation and restart recovery are configured.
- [ ] Add a dashboard after reliable data and use cases exist.
- Exit: supported local operator workflows are scriptable. Network and scheduled automation remain disabled.

## Phase 8 — Expand integrations
- [x] Add a shared provider-neutral discovery contract.
- [x] Add read-only local filesystem and GitHub discovery adapters.
- [x] Add a versioned provider-neutral SQLite resource and observation registry.
- [x] Add explicit CLI refresh workflows and atomic batch persistence.
- [ ] Add further providers based on actual use cases.
- Exit: providers can be added or removed without core redesign.

## First release boundary
Governance, tested policy foundations and read-only resource inventory. No mirroring, production agents, production provider writes or distributed infrastructure.
