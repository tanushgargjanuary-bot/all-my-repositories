# Active Task Record

## Identity

- **Task ID:** portfolio-workflow-integration
- **Title:** Complete the first end-to-end portfolio intelligence workflow
- **Status:** In progress
- **Owner request:** Build missing capabilities on main before reconciling the closed hardening PR.
- **Started:** 2026-12-04
- **Starting main SHA:** 947dd009d8a013490d94fc7e1838538cc1999f66
- **Current main SHA:** 947dd009d8a013490d94fc7e1838538cc1999f66

## Outcome

Expose the existing scan ledger and immutable-revision source inspection through a safe, usable CLI workflow. Preserve partial-scan semantics and keep provider writes disabled.

## Scope

### Included
- Integrate scan history with GitHub discovery.
- Expose scan history and completeness status.
- Expose bounded immutable-revision repository inspection and evidence-linked context packets.
- Add success, partial-failure, repeat-run and security tests.
- Update operator documentation after behaviour is verified.

### Excluded
- Production GitHub writes, merges, deployments or permission changes.
- External agent execution and claims of production readiness.
- Merging or rebasing the closed hardening PR during this milestone.

## Acceptance criteria

- [ ] Discovery records identity label, page/count metadata, warnings and complete/partial/failed status.
- [ ] Partial scans never infer deletion or deactivate unseen resources.
- [ ] Scan history is queryable from the CLI.
- [ ] Inspection pins all reads to one immutable commit SHA and enforces bounds.
- [ ] Context packets include evidence hashes and explicitly grant no permissions.
- [ ] Tests cover success, limits, malformed responses, partial failures and repeat scans.
- [ ] Full test suite and CI pass on the exact final main SHA.

## Current findings

- Main SHA verified as `947dd009d8a013490d94fc7e1838538cc1999f66`.
- Existing `PortfolioWorkflowStore` and immutable-revision inspection are library APIs; CLI integration is missing.
- Main-only branch policy is explicit in `AGENTS.md`.
- The surviving `arena/1a04ba20-all-my-repositories` branch is 15 commits ahead and 8 behind main. It is not being merged or used as the source of truth during this task.
- No live inventory scan has been run by the application; ChatGPT's GitHub connection is not an application runtime credential.

## Verification

| Check | Result |
|---|---|
| Repository identity and permissions | Verified |
| Main head | Verified |
| Existing workflow APIs | Source inspected |
| Local tests | Not run; no repository checkout/runtime is available in this execution |
| CI for current SHA | Not checked |
| Live application scan | Not run |

## Next exact action

Implement the scan-ledger CLI integration on main, with focused tests and explicit partial-scan behaviour.
