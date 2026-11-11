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
- Portfolio scan history is not wired into odp discover-github.
- The new scan/snapshot/agent/task/proposal APIs are not exposed through CLI or network service.
- No live inventory or source scan has been run by the application with its own token.
- PortfolioWorkflowStore task state is separate from orchestration.TaskManager and SecurityStore. This creates competing sources of truth.
- Task budget is stored but actual usage/cost enforcement is not implemented in this workflow module.
- No external agent runtime, hardened process sandbox or production GitHub write adapter exists.
- Workspace symlink checks do not remove hostile filesystem TOCTOU risk.
- The audit hash chain is not immutable against privileged database access.
- SQLite is single-host; there are no cross-database transactions.

## 4. Priority 1 — usable CLI portfolio workflow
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
Inspect PortfolioWorkflowStore, orchestration.TaskManager and SecurityStore. Define the canonical owner for task state, grants, approvals, audit and budget. Prefer reuse or a safe migration over adding another store. Add schema migrations, cross-store consistency tests and recovery tests. Do not silently discard existing data.

Acceptance:
- A task has one authoritative state and one clear lifecycle.
- Identity comes from trusted host authentication, never agent-supplied role fields.
- Access is scoped by agent, resource, action, data class and expiry.
- Revocation and approval checks are deterministic and audited.
- Budgets are enforced or clearly excluded from the accepted task contract.

## 6. Priority 3 — read-only agent handoff workflow
Produce a fresh evidence-backed context packet for a selected target repository. Include exact source revision, instructions, architecture signals, setup/test commands, CI evidence, known gaps and unknowns. A separate read-only agent must be able to prepare a correct next-step plan using the packet plus independently granted target read access.

Acceptance:
- Packet is versioned, bounded and provenance-linked.
- Stale or missing evidence is marked clearly.
- Packet does not grant access or include credentials.
- Target repository instructions and tests remain authoritative.

## 7. Security release gate — writes remain disabled
Do not implement production writes until all of the following exist and are verified: trusted host identity, protected credentials, action-scoped grants, explicit owner approval, provider-side concurrency control, idempotent recovery, hardened process isolation, audit protection, cancellation and disposable-resource integration tests.

Never use a GitHub read-then-write ref update as compare-and-swap. If the provider cannot guarantee the required concurrency semantics, keep the write adapter disabled.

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