# Next Agent Execution Plan

**Priority:** Build the central repository and agent control plane through complete, testable workflows.  
**Branch policy:** Work directly on `main` only.  
**Current verified starting SHA for this handoff:** `ec416cc504e5054606a04e51d40fdefe258c5a39`. Re-fetch before work.

## 1. First actions

1. Follow `AGENTS.md` and `docs/AGENT_OPERATING_PROTOCOL.md`.
2. Read `docs/CONTINUATION_CONTEXT.md`, `docs/CENTRAL_HUB_MODEL.md`, `docs/PRODUCT_SPEC.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/IMPLEMENTATION_AUDIT.md`, `docs/PROJECT_STATUS.md` and relevant decisions.
3. Fetch current `main`, inspect recent commits, source, tests and CI.
4. Run the full test suite and inspect all CLI commands.
5. Build a verified workflow map from CLI input to adapter, policy, storage, output and tests.
6. Create an active task record for substantial work.
7. Do not assume that documentation proves implementation.

## 2. Product target

This repository is the central control plane for all owner-authorised repositories and agents. It must inventory projects, understand their current state, provide reusable context to agents, assign scoped work and mediate actions through deterministic policy.

The hub does not replace target repositories. Source code, issues, pull requests, CI and releases remain authoritative in their providers.

## 3. Phase A — Complete GitHub inventory

**Current implementation update:** Local read-only GitHub discovery supports optional allowlisting, bounded pagination, explicit partial status and persistent scan history. Portfolio list/show/search/export, `portfolio-summary`, scan history/status, `github-status`, read-only `check-branch-protection`, single-repository inspection and bounded `inspect-portfolio` packet generation are implemented. Two live metadata scans returned the same 26 repositories, one page and no warnings; source inspection generated packets for all 26, with one explicitly incomplete due to content limits. The data is local and ignored under `data/`; it does not auto-refresh or grant write control. Local automated checks pass (324 tests, 92% coverage, per-module security floors enforced). The branch-protection preflight is diagnostic only; it grants no write capability.

**Next priority:** Add evidence-backed project profiles, current activity/CI signals and a clear portfolio summary, then wire local task management to a trusted host identity. Keep sync explicit; before treating future scans as complete, inspect their warning/status output. Do not add production write control or claim account coverage beyond the configured credential's returned results.

- Use the application's own narrowly scoped read-only GitHub credential. Do not assume ChatGPT connector credentials are available to the application.
- Enumerate every repository visible to the authenticated identity, including accessible private repositories.
- Follow pagination to completion and record page counts, totals, warnings, errors and completeness.
- Keep allowlist filtering optional; preserve explicit scope when an owner chooses it.
- Store stable GitHub repository ID separately from mutable full name and URL.
- Make repeated scans idempotent and detect renames.
- Preserve last-known-good inventory after partial failure.
- Never infer deletion from partial or failed scans.
- Store credential identity/scope metadata only. Never store or log token values.
- Local tests cover pagination, private metadata, rate limits, malformed payloads, duplicate IDs, rename detection, repeated scans and partial failure. Confirm live provider behavior separately; test cancellation and partial-scan retention at the user-visible workflow boundary.

**Acceptance:** One documented command imports every repository visible to the configured identity and reports whether the scan is complete. A second run creates no duplicates. A partial run cannot deactivate unseen repositories.

## 4. Phase B — Portfolio operations

Implement end-to-end CLI commands backed by the registry:
- connection status and provider identity;
- inventory list, show, search and filters;
- scan status and history;
- refresh and cancellation;
- JSON/CSV export;
- explicit exclusions and owner annotations.

Do not require direct SQLite queries. Do not display secrets.

## 5. Phase C — Repository intelligence

Collect bounded read-only data:
1. README and repository metadata.
2. Directory/file tree with depth, size and entry limits.
3. Language and framework signals.
4. Dependency manifests and lockfiles.
5. Build, test and development commands.
6. CI workflow definitions and latest run evidence.
7. Issues, pull requests, commits, tags and releases.
8. Cross-repository references and dependencies.

Do not execute repository code or install dependencies during discovery. Treat all remote text as untrusted. Store source URL, source revision, observation time, classification and confidence. Separate facts, inferences and unknowns.

## 6. Phase D — Agent-ready project context

Generate a versioned context packet for each repository. Include:
- verified purpose and status;
- architecture/module map;
- setup/build/test/run instructions;
- source and dependency map;
- CI and test evidence;
- current issues/PRs and recent changes;
- security constraints and repository instructions;
- accepted decisions, failed approaches and open questions;
- exact source revision and observation timestamps;
- recommended next task with evidence and confidence.

A context packet is not a replacement for reading current source, tests and `AGENTS.md`. It must link to authoritative files and clearly show stale or missing data.

**Acceptance:** A separate read-only agent, given the hub repository and approved read access to target repositories, can explain the portfolio, select a project and prepare a correct next-step plan without the previous chat. It cannot perform writes.

## 7. Phase E — Agent registry and access grants

- Register agent identity, runtime, model, capabilities, tools, limits, cost and health.
- Separate registration from authorisation.
- Grant access by stable resource ID, action, data class and expiry.
- Deny unknown identities, targets and actions.
- Keep provider credentials outside agent context.
- Add audit records for grant creation, use, denial and revocation.
- Test cross-repository isolation and privilege escalation attempts.

**Acceptance:** An agent can read only repositories and data granted to it. A denied access attempt is recorded. Agent-provided role or actor fields cannot grant authority.

## 8. Phase F — Task orchestration and controlled operations

- Create structured tasks with objective, acceptance criteria, exact target IDs, base revisions, scope, deadline, budget and verification plan.
- Assign tasks to registered agents.
- Provide isolated workspaces and bounded tool access.
- Require approval for writes. Require explicit owner approval for merge, deploy, delete, permission and secret changes.
- Check expected revisions before writes.
- Prevent conflicting tasks from writing to the same target.
- Verify results independently and preserve evidence.
- Reconcile ambiguous external actions before retry.
- Support cancellation and partial success.

**Acceptance:** The owner can create a task for one or more repositories, inspect its scope, approve or deny it, and see exact results and evidence. No agent can expand its own permissions.

## 9. Phase G — Controlled multi-repository workflows

Only after single-repository task execution is secure:
- Resolve all target repositories before execution.
- Capture a base revision for every target.
- Define dependency order and per-repository acceptance criteria.
- Execute bounded steps.
- Verify each target separately.
- Stop on conflicts, policy denial or failed prerequisites.
- Report partial success. Do not claim cross-repository atomicity.
- Provide a recovery plan before any write.

## 10. Deferred work

Do not prioritise dashboard, microservices, Kubernetes, graph database, event streaming, custom agent framework, public API, scheduler or production autonomous write workflows before the phases above work end-to-end.

Production writes require trusted host identity, protected credential storage, process isolation, provider-side idempotency, recovery, audit protection and disposable-resource integration tests.

## 11. Engineering and completion rules

- Deliver one coherent user-visible workflow per milestone.
- Work on `main` only. Re-fetch before every commit and use expected-SHA protection.
- Never force-push, reset, rewrite history or move `main` backwards.
- Add normal, boundary, failure and security tests.
- Run focused tests and the full suite.
- Verify CI for the exact commit.
- Update status, audit, context, work log and handoff only when facts change.
- Report exact commands, outcomes, SHA, CI, live checks, limitations and owner actions.
- Do not describe a design as an implementation or a unit test as live verification.
