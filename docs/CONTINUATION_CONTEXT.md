# Continuation Context — Canonical Agent State

**Last updated:** 2026-11-11  
**Repository:** `tanushgargjanuary-bot/all-my-repositories` (private)  
**Authoritative branch:** `main`  
**Verified baseline before this update:** `5bc8e0440bb4535c6e13cdaea8145f8f6204cbe3`

This is the compact, durable project context. It is not a transcript. The latest source and tests on `main` remain authoritative.

## 1. Product

Build a private personal digital operations platform. It should help its owner discover, understand, organise and coordinate software projects, digital resources, AI agents, tasks, workflows and technical knowledge.

It is not merely a GitHub repository list. GitHub is the first discovery provider. The core remains provider-independent.

Read [PRODUCT_SPEC.md](PRODUCT_SPEC.md) for intended outcomes and [ARCHITECTURE.md](ARCHITECTURE.md) for technical direction.

## 2. Owner's working expectations

- Deliver working software and visible user workflows. Do not substitute architecture, interfaces, plans or Markdown for implementation.
- Inspect the live repository state before acting. Do not trust a prior chat summary or historical SHA as current.
- Work directly on `main`. Do not create branches or PRs for routine work.
- Never force-push, reset, rewrite history or move `main` backwards.
- Use expected-SHA protection for ref updates. Stop and reconcile if the head changed.
- Read `AGENTS.md` and relevant docs before editing.
- Add tests for normal behaviour, errors, edge cases and security boundaries.
- Verify tests and CI for the exact commit. Never claim checks passed without evidence.
- Distinguish designed, implemented, unit-tested, integration-tested, live-verified and production-ready.
- Avoid speculative abstractions, empty modules, unnecessary docs and premature infrastructure.
- Prefer local and low-cost operation. Do not add paid services without a clear reason and owner approval.
- Report user-visible outcomes, exact commands, files, tests, SHA, CI evidence, limitations and owner actions.

The required session lifecycle is in [AGENT_OPERATING_PROTOCOL.md](AGENT_OPERATING_PROTOCOL.md). Repository rules are in [AGENTS.md](../AGENTS.md).

## 3. Product and architecture decisions

1. Modular monolith first.
2. Provider-independent core. Provider-specific behaviour belongs in adapters.
3. CLI first. Build reliable workflows before a dashboard or network API.
4. Read-only discovery first.
5. Evidence before claims. Store source, observation time, confidence, freshness and verification status.
6. Incomplete scans must be visible. Never infer deletion from a partial scan.
7. Keep provider-native IDs separate from mutable names and URLs.
8. Deterministic code enforces identity, permissions, approvals and data integrity. An LLM cannot grant itself authority.
9. Agents do not receive provider credentials.
10. Single-user, single-host initially. SQLite is not distributed coordination.
11. Local and low-cost by default.
12. No premature microservices, Kubernetes, graph database, event streaming, custom agent framework or dashboard.

Read ADRs under `docs/decisions/` before proposing a reversal.

## 4. Repository baseline

At the verified baseline before this update:

- Repository was private and used `main` as its authoritative branch.
- It contained a Python package, local CLI, SQLite-backed modules and unit tests.
- It had provider-neutral discovery contracts and a local provider registry.
- Documentation-only CI for SHA `5bc8e0440bb4535c6e13cdaea8145f8f6204cbe3` completed successfully (run [42889323331](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/42889323331)).
- That CI result is not evidence of a fresh application test run.

Fetch the latest `main` before relying on any SHA, file count, CI state or repository fact.

## 5. Implementation reality — known foundations

Existing local foundations include:

- CLI, configuration, shared models and deterministic policy checks.
- SQLite grants, approvals and audit records.
- Read-only GitHub metadata discovery with an explicit repository allowlist.
- Bounded, metadata-only local filesystem discovery.
- Provider-neutral discovery contracts and GitHub/local adapters.
- Versioned SQLite provider-neutral registry with atomic batch persistence.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts and controlled execution foundations.
- Local health, backup, verification, restore, consistency and interrupted-action operations.

These are local foundations. They are not a complete hosted product.

## 6. Important limitations

- No complete account-wide GitHub inventory workflow.
- No live full-account inventory scan recorded.
- Existing GitHub discovery filters through an explicit allowlist.
- The app does not inherit ChatGPT's GitHub credentials. It needs its own runtime credential.
- No automated repository source analysis or completed portfolio intelligence interface.
- No end-to-end external AI agent delegation.
- No production agent sandbox or hard process isolation.
- No production write adapter or production credential flow.
- No host authentication, production secrets manager or protected HMAC key lifecycle.
- No dashboard, network API, scheduler, worker, remote backup or alert service.
- SQLite coordination is single-host. Adapter timeouts are cooperative.
- Discovered resources remain disabled.

The current code and tests are authoritative. See [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [LIMITATIONS.md](LIMITATIONS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

## 7. Next product milestone

Deliver a working, read-only, account-wide GitHub inventory. Do not spend another milestone on architecture-only work.

Required behaviour:

- Use an owner-configured, narrowly scoped, read-only runtime credential. Never ask for it in chat.
- Enumerate every repository visible to the configured identity, including private repositories the credential can access.
- Follow all pagination and report completeness, pages, totals, warnings and errors.
- Do not silently filter account-wide results through a hard-coded allowlist.
- Preserve stable GitHub repository IDs and detect renames.
- Make repeat scans idempotent.
- Preserve last-known-good data after failed or partial scans.
- Never infer deletion from a partial scan.
- Record provenance and credential identity/scope metadata, never the secret.
- Provide useful CLI output and then list/show/search/filter/refresh/export operations.
- Test pagination, empty accounts, private repositories, rate limits, permission errors, malformed records, duplicate IDs, renames, partial failures and repeat scans.

Do not claim completion until the owner can run the documented command locally, inspect the inventory and see an explicit completeness result.

## 8. Recent handoff work

- The owner requested Markdown-based project handoff so a new agent could continue after a chat change.
- The repository gained a canonical continuation context, copy-ready startup prompt and chronological work log.
- The handoff was then strengthened with a repeatable agent operating protocol and reusable task-state template.
- These updates improve project continuity. They do not implement the GitHub inventory feature.

Historical commits are recorded in [WORK_LOG.md](WORK_LOG.md). Historical SHAs are not current branch heads.

## 9. New-agent startup

1. Read `AGENTS.md`.
2. Read this file, [NEXT_AGENT_PROMPT.md](NEXT_AGENT_PROMPT.md) and [AGENT_OPERATING_PROTOCOL.md](AGENT_OPERATING_PROTOCOL.md).
3. Read [AI_HANDOFF.md](AI_HANDOFF.md), [PRODUCT_SPEC.md](PRODUCT_SPEC.md), [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [PROJECT_STATUS.md](PROJECT_STATUS.md) and [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md).
4. Read relevant architecture, security, data, phase and decision docs.
5. Fetch current `main` SHA. Inspect tree, working state, recent commits and CI.
6. Inspect actual source and tests. Run the existing test suite.
7. Continue with the first incomplete user-visible milestone: GitHub inventory.
8. Use [SESSION_STATE_TEMPLATE.md](SESSION_STATE_TEMPLATE.md) for substantial work.
9. Update persistent state before handoff.

## 10. What cannot transfer

A repository cannot reproduce the exact chat transcript, hidden reasoning, temporary tool state, credentials, connected-app permissions or local machine state.

It can preserve explicit decisions, technical facts, failed approaches, open questions, next actions and verification evidence. If a fact is not recorded in project artifacts, treat it as unknown and ask the owner. Never invent it.

Do not commit secrets, raw credentials, private personal data or sensitive chat exports.
