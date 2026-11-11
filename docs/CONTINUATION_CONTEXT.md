# Continuation Context — Canonical Agent State

**Last updated:** 2026-11-11  
**Repository:** `tanushgargjanuary-bot/all-my-repositories` (private)  
**Authoritative branch:** `main`  
**Historical central-hub baseline:** `ec416cc504e5054606a04e51d40fdefe258c5a39`

This is the compact, durable project context. It is not a transcript. Always fetch current `main`; this SHA is a historical starting point, not a current-head guarantee.

## 1. Product mission

Build a private, provider-independent central control plane for the owner's software portfolio and authorised AI agents.

The hub must:
- discover and inventory repositories and digital projects;
- understand each project's purpose, architecture, dependencies, health and current work;
- preserve decisions, technical knowledge and evidence;
- generate current context packets that new agents can use without prior chats;
- register agents and grant them scoped access;
- create, delegate, inspect, approve, cancel and verify tasks;
- mediate safe operations across one or more repositories;
- maintain a clear audit trail.

This is more than a repository list. GitHub is the first provider, not the permanent architecture boundary. Target repositories remain authoritative for their own source and provider data.

Read [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md) for the intended control-plane model and acceptance tests.

## 2. Owner expectations

- Deliver working software and visible workflows. Do not replace implementation with plans or documentation.
- Inspect the live repository before acting. Do not trust prior chat summaries or historical SHAs as current.
- Work directly on `main`; do not create branches or PRs for routine work.
- Never force-push, reset, rewrite history or move `main` backwards.
- Re-fetch before commits and use expected-SHA protection.
- Read `AGENTS.md` and relevant docs before editing.
- Add normal, failure, edge and security tests.
- Verify tests and CI for the exact commit.
- Distinguish designed, implemented, tested, CI-verified, live-verified and production-ready.
- Avoid speculative abstractions and documentation-only milestones.
- Prefer local and low-cost operation. No paid service without a clear reason and owner approval.
- Report user-visible outcomes, commands, files, tests, SHA, CI, limitations and owner actions.

Follow [AGENT_OPERATING_PROTOCOL.md](AGENT_OPERATING_PROTOCOL.md).

## 3. Architecture and authority

1. Modular monolith first.
2. Provider-independent core. Provider-specific logic stays in adapters.
3. CLI first; API and dashboard later.
4. Source providers remain authoritative. The hub stores references, observations, knowledge and operational state.
5. Stable hub IDs are separate from provider-native IDs, names and URLs.
6. Evidence has provenance, timestamp, source revision, freshness and confidence.
7. Partial scans never imply deletion.
8. Deterministic code enforces identity, permissions, approval, budgets, limits and audit.
9. Agents do not receive provider credentials.
10. Agent registration does not grant access. Grants bind agent, resource, action, data class and expiry.
11. Autonomy is scoped per action, not per agent.
12. Multi-repository operations need per-target base revisions and independent verification. No cross-provider atomicity is assumed.
13. Single-user and single-host first. SQLite does not provide distributed coordination.
14. Read-only discovery first. Production writes stay disabled until security gates pass.

See [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [AGENT_POLICY.md](AGENT_POLICY.md) and [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md).

## 4. Owner's central-hub requirement

The owner explicitly wants this repository to act as the central hub for all repositories, so any authorised agent can use it to understand and control other repositories.

Interpret "control" as a governed capability, not unrestricted access:
- Observe and analyse repositories within explicit read grants.
- Prepare plans and patches in isolated workspaces.
- Propose state-changing operations for review.
- Execute only the exact actions authorised by deterministic policy and required human approval.
- Never let an agent expand its own scope or obtain raw credentials.

A read-only agent should be able to use the hub context and approved read access to target repositories. It must not be able to write. The hub cannot transfer permissions that the agent does not have.

## 5. Current implementation reality

At the verified starting point for this scope update, the repository contains:
- Python package and local CLI;
- deterministic local policy and SQLite grants, approvals and audit;
- GET-only GitHub discovery for all accessible repositories or an optional allowlist;
- CLI portfolio listing, detail, search and metadata-only context packet generation;
- bounded metadata-only local filesystem discovery;
- provider-neutral adapter contracts and GitHub/local adapters;
- versioned SQLite provider registry;
- evidence-backed project intelligence foundations;
- agent registry, task contracts and controlled execution foundations;
- local health, backup, verification, restore, consistency and action-resolution operations;
- a broad documentation and CI baseline.

These are local foundations. They do not prove a complete central control plane.

## 6. Confirmed gaps

- No live full-account inventory scan has been run by the application. Unfiltered discovery is implemented, but live completeness still needs verification with the application's runtime token.
- No live full-account inventory scan recorded.
- Basic portfolio list/detail/search CLI commands are implemented. Scan history, export and explicit completeness history remain outstanding.
- No complete repository source, dependency, CI, issue and PR intelligence.
- Basic metadata-only Markdown context packets are implemented. Source intelligence and repository-specific knowledge are not yet included.
- No end-to-end external agent delegation or cross-repository workflow.
- No production host identity, secret manager, hard sandbox or production write adapter.
- No network API, dashboard, scheduler, background worker, monitoring or alert service.
- SQLite coordination is single-host. Adapter timeouts are cooperative.
- No production deployment.

The application does not inherit ChatGPT's GitHub credentials. It needs its own runtime credential. Never request tokens in chat or commit them.

## 7. Priority order

1. Complete read-only account-wide GitHub inventory with pagination and partial-scan safety.
2. Portfolio CLI: list, show, search, filter, refresh, scan history and export.
3. Repository intelligence from bounded, read-only metadata and file inspection.
4. Evidence-backed per-repository context packets.
5. Agent registry, scoped grants and denial tests.
6. Task orchestration with base revisions, approval, cancellation and audit.
7. Read-only cross-repository agent workflow.
8. Controlled write workflows after security and recovery gates.
9. Monitoring, automation and dashboard.

See [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md) for acceptance criteria.

## 8. New-agent startup

1. Read `AGENTS.md`.
2. Read this file, [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md), [NEXT_AGENT_PROMPT.md](NEXT_AGENT_PROMPT.md) and [AGENT_OPERATING_PROTOCOL.md](AGENT_OPERATING_PROTOCOL.md).
3. Read [AI_HANDOFF.md](AI_HANDOFF.md), [PRODUCT_SPEC.md](PRODUCT_SPEC.md), [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [PROJECT_STATUS.md](PROJECT_STATUS.md) and [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md).
4. Read relevant security, data, phase, integration and decision docs.
5. Fetch current `main`, inspect tree, recent commits and CI.
6. Inspect source and tests. Run the complete suite.
7. Select the first incomplete user-visible milestone.
8. Record active task state and update persistent records before handoff.

## 9. Context-transfer limits

The repository can preserve explicit project facts, decisions, failed approaches, open questions and evidence. It cannot reproduce the exact prior chat, hidden reasoning, temporary tool state, credentials, connected-app permissions or local machine state.

If a fact is not in the repository or verified source, mark it unknown and ask. Never invent it. Never commit secrets or sensitive chat exports.


## 10. First usable portfolio MVP

The local MVP workflows are implemented on current `main`:
- `odp discover-github --db ./var/portfolio.sqlite3` discovers all repositories visible to the configured identity. Add repeatable `--allow OWNER/REPOSITORY` options to narrow scope.
- `odp repos-list --db ./var/portfolio.sqlite3 [--query TEXT]` lists and searches the local index.
- `odp repos-show OWNER/REPOSITORY --db ./var/portfolio.sqlite3` shows one indexed repository.
- `odp context OWNER/REPOSITORY --db ./var/portfolio.sqlite3 --output ./contexts/repo.md` writes a metadata-only context packet.

Set `ODP_GITHUB_TOKEN` in the application runtime environment. The app does not inherit ChatGPT's connected GitHub credentials. Do not paste tokens into chat or command-line arguments.

Discovery is GET-only. It does not clone source or write to GitHub. The default page limit is 10 pages of up to 100 repositories. Increase `--max-pages` when required. Page-limit, rate-limit and malformed-entry cases are marked partial. Partial scans do not prove inventory completeness and do not mark unseen resources as deleted.

The context packet is a starting index, not a code audit. The agent must read the live target repository's `AGENTS.md`, source and tests. No external agent runtime, task delegation or GitHub write adapter is included in this MVP.


## Current implementation addendum — 2026-11-11

Latest verified source commit: 5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4.

New module src/odp_core/portfolio_workflows.py provides persistent scan history, stable-ID rename observations, safe partial-scan semantics, source snapshots, scoped agent grants, authenticated owner/agent facade, exact-revision task records, bounded local proposal workspaces, proposal digests, owner approval, expiry, revision checks, uncertain-outcome reconciliation and versioned context packets. GitHubReadOnlyClient.inspect_repository performs bounded static inspection at one immutable revision.

CI run 43077340052 passed for the exact commit. APIs are library interfaces, not CLI/hosted workflows. Scan history is not wired into odp discover-github. No live scan was run. No external agent runtime, hard sandbox or GitHub write adapter exists. The apply callback requires provider-side compare-and-swap. Workflow storage is single-host SQLite and audit is not immutable against privileged access.

Next: integrate scan ledger and source snapshots into CLI; add trusted operator interfaces; unify task state/cost accounting with orchestration.TaskManager; harden workspace isolation; implement GitHub writes only with provider-side concurrency guarantees.


## 2026-11-12 — Fresh-agent readiness correction

The older sections above contain historical snapshots and some outdated next-priority statements. For current agent handoff, use this precedence: latest source/tests on main, AGENTS.md, docs/AGENT_READINESS.md, docs/AGENT_OPERATING_PROTOCOL.md, then the refreshed docs/NEXT_AGENT_PROMPT.md and docs/NEXT_AGENT_PLAN.md. Historical SHAs in this file are not current-head claims.

Current implementation reality: GitHub metadata discovery and portfolio CLI commands exist. Immutable-revision source inspection and scan/grant/task/proposal workflows exist as library APIs. Scan history is not connected to discover-github. The new workflow APIs are not exposed through CLI or network service. Task state is split across PortfolioWorkflowStore, orchestration.TaskManager and SecurityStore. No live application scan, external agent runtime, hardened sandbox or production GitHub write adapter exists. See docs/AGENT_READINESS.md for the complete boundary.

First engineering priority: connect the scan ledger and immutable source snapshots to a usable, trusted CLI workflow. Preserve partial-scan safety. Then reconcile the task/security stores. Do not add more orchestration layers before these workflows work end-to-end.