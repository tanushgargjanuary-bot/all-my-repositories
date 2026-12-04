# Next Agent Execution Plan

**Current state:** Local foundations and several portfolio/agent workflow APIs exist. The product is not a production control plane. Always fetch main; do not trust historical SHAs in this file.
**Branch policy:** main only, forward-only, expected-SHA guarded updates.

## 1. Start-up gate
1. Follow AGENTS.md and docs/AGENT_OPERATING_PROTOCOL.md.
2. Complete docs/AGENT_READINESS.md startup checks.
3. Inspect current source, tests, config, recent commits and CI.
4. Run the full test suite and CLI help.
5. Create an active task record for substantial work.
6. Define acceptance criteria and risks before coding.

## 2. Verified implementation baseline
- GitHub GET-only metadata discovery supports account-visible discovery and optional allowlists.
- CLI commands include discover-github, repos-list, repos-show and metadata-only context generation.
- Provider-neutral discovery contracts/adapters and a versioned SQLite registry exist.
- Bounded local metadata discovery exists.
- GitHubReadOnlyClient.inspect_repository reads selected files at an immutable revision, applies limits, rejects truncated trees and does not execute code.
- PortfolioWorkflowStore contains scan history, snapshots, grants, task/proposal records and audit state.
- PortfolioWorkflowService provides an authenticated facade only when supplied with a trusted host authenticator.
- WorkspaceManager materialises bounded patch files; it is not a hardened sandbox.

## 3. Known gaps — do not hide
- The CLI now wires scan history into `odp discover-github`, exposes `odp scan-history`, and provides bounded `odp inspect-github --packet` source/context workflows.
- No live inventory or source scan has been run by the application with its own runtime token.
- Network service remains unimplemented.
- PortfolioWorkflowStore task state is separate from orchestration.TaskManager and SecurityStore. This creates competing sources of truth.
- Task budget is stored but actual usage/cost enforcement is not implemented in this workflow module.
- No external agent runtime, hardened process sandbox or production GitHub write adapter exists.
- Workspace symlink checks do not remove hostile filesystem TOCTOU risk.
- The audit hash chain is not immutable against privileged database access.
- SQLite is single-host; there are no cross-database transactions.

## 4. Priority 1 — usable CLI portfolio workflow (complete)

**Verified on 2026-12-04:** scan history, immutable-revision inspection and evidence-linked context packet CLI are implemented. Partial/failed scan handling and authority boundaries are tested. CI passed 140 tests on Python 3.11 and 3.12 at `f06034137ecab83834f1b026711862e15e36d574` (run [47304410536](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304410536)).
Integrate scan ledger into discover-github. Capture authenticated identity label, actual pages, counts, warnings, status and stable native IDs. Preserve existing inventory after partial failures. A partial scan must never infer deletion. Expose scan history and completeness in CLI output.

Add a bounded inspect-github command or equivalent trusted local interface. Pin all tree/file reads to one commit SHA. Persist source snapshots and generate evidence-linked context packets. Never execute remote code.

Acceptance:
- One documented command performs an account-visible read-only scan.
- Output clearly reports complete, partial or failed status and why.
- Scan history is durable and repeat runs do not create duplicates.
- Partial scans do not deactivate or delete unseen resources.
- Source inspection records exact revision and evidence hashes.
- Tests cover pagination, limits, rate limits, malformed responses, truncation, repeated scans, rename and partial failure.

## 5. Priority 2 — one task and security source of truth

**Current state (2026-12-04):** SecurityStore and OrchestrationStore now have schema version guards; the optional workflow consistency audit detects dangling references and proposal revision drift. This does not unify task state. The stores currently represent distinct domains: portfolio planning/proposals versus executable orchestration tasks. SecurityStore owns execution grants/approvals/audit; PortfolioWorkflowStore.agent_grants is a separate portfolio capability grant. The architecture now documents this boundary. A stable planning-to-execution link and recovery-safe bridge remain open.
Inspect PortfolioWorkflowStore, orchestration.TaskManager and SecurityStore. Define the canonical owner for task state, grants, approvals, audit and budget. Prefer reuse or a safe migration over adding another store. Add schema migrations, cross-store consistency tests and recovery tests. Do not silently discard existing data.

Acceptance:
- A task has one authoritative state and one clear lifecycle.
- Identity comes from trusted host authentication, never agent-supplied role fields.
- Access is scoped by agent, resource, action, data class and expiry.
- Revocation and approval checks are deterministic and audited.
- Budgets are enforced or clearly excluded from the accepted task contract.

## 6. Priority 3 — read-only agent handoff workflow (complete)

**Verified on 2026-12-04:** context packet schema v2 now includes static project signals, declared test commands, setup hints, immutable CI configuration evidence and explicit no-execution/no-live-CI boundaries. CI passed 143 tests on Python 3.11 and 3.12 at `7785439c01a30959b5f2319aaf13c204aee1971a` (run [47305376081](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47305376081)).
Produce a fresh evidence-backed context packet for a selected target repository. Include exact source revision, instructions, architecture signals, setup/test commands, CI evidence, known gaps and unknowns. A separate read-only agent must be able to prepare a correct next-step plan using the packet plus independently granted target read access.

Acceptance:
- Packet is versioned, bounded and provenance-linked.
- Stale or missing evidence is marked clearly.
- Packet does not grant access or include credentials.
- Target repository instructions and tests remain authoritative.

## 7. GitHub draft-PR publishing — local prototype implemented
The local CLI now has a narrow publisher for owner-approved proposals. It rechecks the approved base revision, creates a commit whose parent is that revision, creates a new unique branch and opens a draft PR. It does not update the default branch, force-update refs or merge PRs. A separate fine-grained write token and an exact CLI confirmation phrase are required.

This is a trusted single-user local prototype, not a production multi-user write service. The CLI owner ID is not cryptographic identity. The publisher uses a revision preflight and a create-only branch ref; it does not provide an atomic compare-and-swap on the default branch. If the base moves in the narrow race window, the PR can be stale but the default branch is not overwritten. Uncertain provider outcomes enter reconciliation_required and must not be retried blindly.

Before hosted production writes: trusted host identity and approval UI, protected secret management, isolated execution, provider-operation idempotency/reconciliation, stronger audit protection, cancellation and disposable-resource integration tests are still required.

## 8. Deferred work
Do not prioritise dashboard, microservices, Kubernetes, graph database, event streaming, custom agent framework, scheduler, hosted API or autonomous multi-repository writes before the workflows above work end-to-end.

## 9. Completion requirements
- Implement one coherent user-visible workflow per milestone.
- Add normal, boundary, failure, security and recovery tests.
- Run focused tests and the full suite.
- Verify CI for the exact final SHA.
- Run live checks only with owner-authorised credentials; never claim a mock is live verification.
- Update status, audit, continuation context and work log only after code behaviour is established.
- Report exact commands, outcomes, SHA, CI URL, live evidence, limitations and owner actions.

## 10. December 4 implementation update
- Wired the CLI to immutable GitHub source snapshots and durable scan history.
- Added owner-scoped task inspection and optimistic task transitions.
- Added proposal creation, exact-digest owner approval and expiry.
- Added GitHub publisher for approved proposals: commit on a fresh branch, draft PR only, no default-branch update or merge.
- Added CLI and adapter tests for approval, revision conflicts, path traversal, token handling and draft-only behaviour.
- Updated README, CLI reference and getting-started instructions.
- Still not implemented: dashboard, hosted API, real agent runtime/delegation, hardened sandbox, issue/PR intelligence, cross-store unified task source, production-grade trusted identity, full recovery/idempotency and deployment.
- Verification: CI passed on exact SHA `f06034137ecab83834f1b026711862e15e36d574`, Python 3.11 and 3.12, 140 tests per matrix job and CLI smoke tests (run [47304410536](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304410536)).
- Follow-up consistency audit: optional `odp consistency --workflow-db` checks workflow grants, targets, snapshots, scan items and proposal revisions against the resource registry. CI passed 142 tests per Python version at `fe8e507b2269338db26231b464a9c69872463e08` (run [47304874963](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304874963)). This detects drift; it does not unify stores or repair records.


## 11. December 4 consistency audit update
- Added optional portfolio workflow database inspection to the existing read-only consistency command.
- Detected dangling workflow grants, task target resources, source snapshots and scan items; validated proposal resource/revision against parent task targets.
- Malformed task target JSON becomes an explicit finding.
- Existing four-store invocation remains compatible. No automatic repair or migration is performed.
- Next priority remains defining one authoritative task lifecycle across PortfolioWorkflowStore and OrchestrationStore, with SecurityStore as the owner of execution grants/approvals/audit. The current audit only surfaces cross-store drift.
- The portfolio workflow task budget is currently planning metadata, not enforced execution spend.


## 12. December 4 read-only handoff update
- Bounded source inspection now derives languages, manifests, test paths and CI workflow files from one immutable revision.
- Context packets include declared test commands, manifest-based setup hints and CI configuration evidence hashes.
- Packets clearly state that tests were not executed, dependencies were not installed and live CI status was not queried.
- Packet schema is version 2; permission-free and redaction guarantees remain.
- CI run [47305376081](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47305376081) passed 143 tests on Python 3.11 and 3.12.


## 13. December 4 SQLite schema guard update
- SecurityStore and OrchestrationStore now reject future `PRAGMA user_version` values and mark compatible legacy version-0 databases as version 1.
- Existing data is preserved; no structural migration was performed.
- CI run [47305734726](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47305734726) passed 145 tests on Python 3.11 and 3.12.
- Remaining Priority 2 work: define a stable, recovery-safe planning-task to execution-task relationship, or formally split the domains in the product API. Do not silently merge the stores.
