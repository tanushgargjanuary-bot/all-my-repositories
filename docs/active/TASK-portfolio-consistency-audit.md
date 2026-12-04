# Active Task Record

## Identity
- **Task ID:** portfolio-consistency-audit
- **Title:** Extend read-only consistency checks to the portfolio workflow store
- **Status:** In progress
- **Started:** 2026-12-04
- **Authoritative branch:** main

## Outcome
Add a safe, optional cross-store consistency audit for scan history, repository snapshots, agent grants, tasks and proposals. Detect dangling references and revision mismatches without mutating or reconciling any store.

## Scope
- Add an optional workflow database to the existing consistency command.
- Validate portfolio references against the provider-neutral resource registry.
- Validate proposal targets and base revisions against their parent task.
- Keep the audit read-only and backward-compatible when no workflow database is supplied.
- Add normal, malformed-data and missing-resource tests.
- Update operator documentation after CI verification.

## Excluded
- Automatic repair, deletion, grant revocation or task migration.
- Unifying PortfolioWorkflowStore, OrchestrationStore and SecurityStore.
- Production identity, remote services or autonomous writes.

## Acceptance criteria
- [ ] Existing four-store consistency command remains compatible.
- [ ] Optional portfolio workflow database is checked read-only.
- [ ] Missing resource references and invalid task/proposal relationships are reported.
- [ ] Malformed workflow records fail safely with an actionable diagnostic.
- [ ] Tests and CI pass on the exact final main SHA.

## Verification
Pending.
