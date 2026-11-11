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

**MVP implementation update:** The GitHub client now supports unfiltered account-visible discovery, and the CLI now supports `repos-list`, `repos-show` and metadata-only `context` generation. The remaining Phase A work is to verify the live scan with an owner-provided runtime token, add explicit scan-run/completeness history, test safe partial-scan retention and add rename-aware inventory presentation.

This is the immediate implementation priority.

- Use the application's own narrowly scoped read-only GitHub credential. Do not assume ChatGPT connector credentials are available to the application.
- Enumerate every repository visible to the authenticated identity, including accessible private repositories.
- Follow pagination to completion and record page counts, totals, warnings, errors and completeness.
- Remove the current hard-coded allowlist as a mandatory filter for account-wide inventory. Preserve optional owner-controlled exclusions.
- Store stable GitHub repository ID separately from mutable full name and URL.
- Make repeated scans idempotent and detect renames.
- Preserve last-known-good inventory after partial failure.
- Never infer deletion from partial or failed scans.
- Store credential identity/scope metadata only. Never store or log token values.
- Test pagination, empty accounts, private repositories, permission errors, rate limits, malformed payloads, duplicate IDs, renames, repeated scans, cancellation and partial failure.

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


## 12. Implementation update — 2026-11-11

Library capabilities now implemented and covered by CI:
1. Repository intelligence: immutable-revision Git tree and selected-file inspection; truncated-tree rejection; symlink/submodule exclusion; strict limits.
2. Persistent scan history: status, warnings, counts and stable-ID rename observations; partial scans never infer deletion. CLI integration remains open.
3. Agent access manager: resource/action/data-class/expiry grants, revocation and authenticated service facade.
4. Task records: objective, target base revisions, criteria, budget and deadline. Existing orchestration.TaskManager remains separate and richer.
5. Local workspace: bounded proposal materialisation without code execution. Not a hard sandbox.
6. Approval and controlled apply boundary: proposal digest, owner approval, expiry, revision recheck and reconciliation-required state. No production GitHub write adapter exists because safe provider-side compare-and-swap is not yet available.

### Next work
A. Wire scan ledger into discover-github and expose scan history. Record real page counts and identity labels. Keep partial scans non-destructive.
B. Add CLI or trusted local service for inspect/snapshot/context, pinning one commit SHA.
C. Reconcile PortfolioWorkflowStore task records with orchestration.TaskManager and SecurityStore. Avoid competing sources of truth.
D. Add workspace retention and stronger filesystem race protection before untrusted agent execution.
E. Implement a GitHub write adapter only when provider-side compare-and-swap, idempotency and recovery are guaranteed. Do not use read-then-write ref updates.
F. Add disposable-resource integration tests and verify actual app token permissions. No live checks have been performed.
