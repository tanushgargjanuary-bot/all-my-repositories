# Continuation Context — Canonical Agent State

**Last updated:** 2026-11-11  
**Repository:** `tanushgargjanuary-bot/all-my-repositories` (private)  
**Authoritative branch:** `main`  
**Context baseline before this handoff update:** `e793fb287b916aa935586c6f3179c55569f4144c`

This file is the compact, durable record of the project context that a new agent needs. It complements, and does not replace, source code, tests, `AGENTS.md`, the product specification or the implementation audit.

## 1. What this project is

Build a private, personal digital operations platform. It should help its owner discover, understand, organise and coordinate software projects, digital resources, AI agents, tasks, workflows and technical knowledge.

It is **not** just a GitHub repository list. GitHub is the first discovery provider. The core must remain provider-independent.

The long-term product direction is in [PRODUCT_SPEC.md](PRODUCT_SPEC.md). The architecture direction is in [ARCHITECTURE.md](ARCHITECTURE.md).

## 2. Owner's working expectations

These are project requirements for an AI agent working in this repository:

- Deliver working software and visible user workflows. Do not substitute architecture, interfaces, plans or Markdown for implementation.
- Inspect the live repository state before acting. Do not trust a previous chat summary or historical SHA as current.
- Work directly on `main`. Do not create branches or pull requests for routine work.
- Never force-push, reset, rewrite history or move `main` backwards.
- Use an expected-SHA guard for ref updates. Stop and reconcile if the head changed.
- Read `AGENTS.md` and relevant documentation before editing.
- Add tests for normal behaviour, errors, edge cases and security boundaries.
- Run tests. Verify the exact commit and CI evidence. Never claim checks passed without evidence.
- Keep claims honest. Distinguish designed, implemented, unit-tested, integration-tested, live-verified and production-ready.
- Avoid speculative abstractions, empty modules, unnecessary documentation and premature infrastructure.
- Prefer local and low-cost operation. Do not add paid services without a clear reason.
- Report user-visible outcomes, exact commands, files, tests, commit SHA, CI state, limitations and owner actions.

See [AGENTS.md](../AGENTS.md) and [DEVELOPMENT_WORKFLOW.md](DEVELOPMENT_WORKFLOW.md) for enforceable repository workflow instructions.

## 3. Product and architecture decisions

Treat these as current project direction unless the owner changes them:

1. **Modular monolith first.** Do not split services without measured need.
2. **Provider-independent core.** Provider-specific behaviour belongs in adapters.
3. **CLI first.** Build reliable workflows before a dashboard or network API.
4. **Read-only discovery first.** Do not add write access as a shortcut.
5. **Evidence before claims.** Store source, observation time, confidence, freshness and verification state.
6. **Incomplete scans must be visible.** Never treat a partial scan as complete. Never infer deletion from a partial scan.
7. **Stable provider identity.** Keep provider-native IDs separate from mutable names and URLs.
8. **Deterministic security.** Code enforces identity, permissions, approvals and data integrity. An LLM cannot grant itself authority.
9. **Least privilege.** Agents do not receive provider credentials.
10. **Single-user, single-host initially.** SQLite is not distributed coordination.
11. **Local and low-cost by default.** Do not introduce mandatory paid infrastructure without owner approval.
12. **No premature complexity.** No Kubernetes, microservices, graph database, event streaming, custom agent framework or dashboard until the underlying workflow justifies it.

The existing ADRs under `docs/decisions/` record architecture decisions. Read them before proposing a reversal.

## 4. Current repository facts

At the context baseline:

- The repository is private.
- The default branch is `main`.
- The connected GitHub identity had admin, maintain, push and pull permissions.
- `main` was at `e793fb287b916aa935586c6f3179c55569f4144c`.
- The repository contained a Python package, local CLI, SQLite-backed modules and tests.
- The repository had 35 Markdown files under `docs/` after the previous documentation expansion.
- The previous documentation-only commit added setup, CLI, testing/CI, data model, integration development, threat model, index and workflow guides.

Re-fetch the current branch and inspect the current tree before relying on any of these counts or SHAs.

## 5. Implementation reality — do not overstate it

Existing local foundations include:

- CLI, configuration, shared models and policy checks.
- Durable SQLite grants, approvals and audit records.
- Read-only GitHub metadata discovery with an explicit repository allowlist.
- Bounded, metadata-only local filesystem discovery.
- Provider-neutral discovery contracts and GitHub/local adapters.
- Versioned SQLite provider-neutral registry with atomic batch persistence.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local health, backup, verification, restore, consistency and interrupted-action operations.

Important limitations:

- No complete account-wide GitHub inventory workflow.
- No live full-account inventory scan recorded.
- The existing GitHub client filters repositories through an explicit allowlist.
- The app does not inherit ChatGPT's GitHub credentials. It needs its own runtime credential.
- No repository source analysis workflow.
- No completed portfolio intelligence interface.
- No end-to-end external agent delegation.
- No production agent sandbox or hard process isolation.
- No production write adapter or production credential flow.
- No host authentication, production secrets manager or protected HMAC key lifecycle.
- No dashboard, network API, scheduler, worker, remote backup or alert service.
- SQLite coordination is single-host. Adapter timeouts are cooperative.
- All discovered resources remain disabled.

The code and tests on current `main` are authoritative. See [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [LIMITATIONS.md](LIMITATIONS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

## 6. Why GitHub inventory is the next milestone

Earlier work built provider contracts and a registry, but it did not yet give the owner a complete, useful view of all repositories accessible to the configured GitHub identity.

The next deliverable is therefore a **working, read-only, account-wide GitHub inventory**, not another architecture layer.

Required behaviour:

- Use an owner-configured, narrowly scoped, read-only runtime credential. Never ask the owner to paste it into chat.
- Enumerate all repositories visible to that identity, including private repositories the credential can access.
- Follow pagination to completion and report completeness, pages, totals, warnings and errors.
- Do not silently filter account-wide results through a hard-coded allowlist. Keep optional exclusions separate.
- Preserve stable GitHub repository IDs and track renamed repositories.
- Make repeated scans idempotent.
- Preserve last-known-good records after failed or partial scans.
- Never infer deletion from a partial scan.
- Record scan provenance and credential identity/scope metadata without storing the secret.
- Provide useful CLI output and, after ingestion works, list/show/search/filter/refresh/export operations.
- Test pagination, empty accounts, private repositories, rate limits, permission errors, malformed data, duplicate IDs, rename detection, partial failure and repeat scans.

Do not claim this is complete until the owner can run the documented command locally, inspect the resulting inventory, and see an explicit completeness result.

## 7. Recent work and history

The following work was recorded in the previous session:

- The owner clarified that they want project context stored in Markdown so another AI agent can continue.
- A first documentation expansion added an implementation audit, product specification, next-agent plan, handoff, limitations, project status and README links.
- A second documentation expansion added getting started, CLI reference, testing/CI, data model, integration development, threat model, documentation index and development workflow guides. It also updated `AGENTS.md`, README, handoff and changelog.
- The owner then asked whether this documentation was enough for a new AI agent to continue seamlessly. The answer is no: the documentation was strong but lacked a single canonical continuation record, copy-ready agent instructions, and a durable record of session-level decisions and state.
- This update addresses those handoff gaps. It does not implement the GitHub inventory feature.

Known historical commits:
- `4cb161c9d6ef720840910e7ddbc4f8a1701f99b4` — first implementation/product/handoff documentation expansion.
- `e793fb287b916aa935586c6f3179c55569f4144c` — second documentation expansion.
- `1488edd31515edb24c31e7ed536dab6c9c5bcd9d` — earlier implementation audit baseline, not current HEAD.

## 8. Required startup procedure for a new agent

1. Read `AGENTS.md`.
2. Read this file and [NEXT_AGENT_PROMPT.md](NEXT_AGENT_PROMPT.md).
3. Read [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md), [AI_HANDOFF.md](AI_HANDOFF.md), [PRODUCT_SPEC.md](PRODUCT_SPEC.md), [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [PROJECT_STATUS.md](PROJECT_STATUS.md) and [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md).
4. Read the relevant architecture, security, data, phase and decision documents.
5. Fetch the current `main` SHA. Confirm the working tree and branch state in the local clone.
6. Inspect recent commits and the actual source/tests related to the task.
7. Run the full test suite from a clean environment. Record exact output.
8. Inspect all CLI commands and map each advertised workflow to code, storage, output and tests.
9. Continue with the first incomplete user-visible milestone. At this point, that is GitHub inventory.
10. Update this context, work log, handoff and status after meaningful work.

## 9. Context that this repository cannot preserve

This repository cannot reproduce the exact prior chat transcript, hidden reasoning, temporary tool state, credentials, connected-app permissions or local machine state.

It can preserve explicit decisions, project history, implementation facts, failed approaches, open questions, next actions and verification evidence. If a fact is not recorded here or in another project artifact, a new agent must treat it as unknown and ask the owner rather than invent it.

Do not commit secrets, raw credentials, private personal data or chat exports containing sensitive information. Record decisions and technical facts, not sensitive transcript dumps.
