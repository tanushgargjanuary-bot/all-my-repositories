# Roadmap

This roadmap is capability-gated. Dates are not promises. Do not skip a gate because a demo works once.

## Phase 0 — Governance and foundation
- [x] Confirm private repository visibility.
- [x] Inspect existing foundation branch and PR.
- [ ] Update and review the foundation PR documentation.
- [ ] Approve vision, architecture, security, data and agent policies.
- [ ] Record initial architecture decisions and project status.
- [ ] Add lightweight documentation and repository checks.
- Exit: consistent documents, explicit scope, no enabled source sync, no autonomous write authority.

## Phase 1 — Technical skeleton
- [ ] Select runtime and packaging approach.
- [ ] Define module boundaries and versioned contracts.
- [ ] Add validated configuration, logging, errors and health reporting.
- [ ] Add test and CI structure with minimal permissions.
- [ ] Add schema versioning and migration strategy.
- Exit: reproducible local setup, tested core contracts and safe configuration.

## Phase 2 — Resource registry and discovery
- [ ] Define stable resource identity and provider mapping.
- [ ] Implement read-only GitHub discovery.
- [ ] Record provenance, timestamps, freshness and visibility.
- [ ] Detect duplicates and ambiguous identities.
- [ ] Add rate-limit handling and partial-result reporting.
- Exit: evidence-backed inventory with no write access.

## Phase 3 — Project intelligence and knowledge
- [ ] Generate project profiles from evidence.
- [ ] Separate verified, observed, inferred, unknown and outdated claims.
- [ ] Record decisions, investigations and relationships.
- [ ] Add refresh and stale-data rules.
- Exit: profiles trace to current source evidence.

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
- [ ] Add a dashboard only when reliable data and use cases justify it.
- Exit: automation is bounded, observable and easy to stop.

## Phase 8 — Expand integrations
- [ ] Add providers based on actual use cases.
- [ ] Require adapter contract and security tests.
- [ ] Measure provider reliability and maintenance cost.
- [ ] Keep integrations optional and replaceable.
- Exit: providers can be added or removed without core redesign.

## First release boundary
Governance, a tested technical skeleton and read-only resource inventory. No repository mirroring, autonomous agents, production deployment, automatic merges, large dashboard or distributed infrastructure.
