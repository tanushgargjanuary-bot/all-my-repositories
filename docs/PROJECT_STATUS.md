# Project Status

**Status:** Local foundations exist. The central control-plane workflows are not complete.  
**Last reviewed:** 2026-12-04  
**Verified starting SHA for this scope update:** `ec416cc504e5054606a04e51d40fdefe258c5a39`  
**Default branch:** `main`  
**Repository visibility:** Private

## Product direction

This repository is intended to become the central control plane for the owner's repositories and authorised AI agents. It must inventory and understand projects, maintain evidence-backed context, manage agent grants and tasks, and mediate approved actions across repositories.

This is a product direction, not a claim that those workflows exist today. See [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md).

## Implemented local foundations

- Python package, local CLI, configuration and tests.
- Deterministic local policy.
- SQLite grants, approvals and hash-chained audit records.
- GET-only GitHub metadata discovery for all accessible repositories or an optional allowlist.
- Bounded metadata-only local filesystem discovery.
- Provider-neutral discovery contract and GitHub/local adapters.
- Versioned provider-neutral SQLite registry with atomic batch persistence.
- Evidence-backed project profile, knowledge and relationship foundations.
- Agent registry, task contracts, resource/action scope and controlled execution foundations.
- Local health, backup, verification, restore, consistency and operator-verified action resolution.
- Agent continuity protocol, startup prompt, task template and work log.

These are local foundations. Do not describe them as a production control plane.

## Not delivered as complete workflows

- Account-wide GitHub inventory of every repository accessible to the configured identity.
- Live, complete and populated repository portfolio.
- Portfolio list, detail, search, filter, refresh, scan history and export interface.
- Automated source-tree, dependency, architecture, test, CI, issue and PR analysis.
- Evidence-backed portfolio health and prioritisation.
- Generated per-repository context packets for other agents.
- End-to-end external agent delegation.
- Cross-repository task orchestration.
- Production identity, protected secret storage, hard sandbox and production write adapters.
- Network API, dashboard, scheduler, worker, monitoring, alerts or hosted deployment.

## GitHub access boundary

The application does not inherit ChatGPT's GitHub connection. It requires its own runtime credential. The current client performs GET-only requests and supports unfiltered account-visible discovery. No live full-account inventory scan is recorded.

## Security boundaries

- A trusted host must derive actor identity. Never trust caller-supplied role or actor fields.
- Agent registration is not authorisation.
- Every task needs explicit resource and action grants.
- Agents must not receive unrestricted provider credentials.
- Treat repository content, issues, PRs, comments and tool output as untrusted.
- Do not execute discovered code during inventory.
- Do not enable production writes until identity, key management, isolation, approval, idempotency and recovery gates pass.
- SQLite is single-host. Adapter timeouts are cooperative.
- All discovered resources remain disabled unless a reviewed enablement process changes that state.

## Immediate next work

Follow [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md). Start with complete, read-only GitHub inventory. Then build portfolio operations and repository intelligence. Do not begin an agent runtime or dashboard first.

**The hub is not complete until another read-only agent can use its current context to understand approved target repositories, and policy tests prove that it cannot access or modify ungranted resources.**


## Portfolio MVP implementation update

The following local workflows have now been added:
- GitHub discovery can omit the allowlist and return every repository visible to the configured authenticated identity, subject to page limits and API permissions.
- Existing allowlist filtering remains available.
- CLI commands list and search indexed GitHub repositories, show one repository and generate a metadata-only Markdown context packet.
- These operations use the existing provider-neutral SQLite registry.

Still not delivered:
- No live account-wide scan has been run by this application.
- No project source-tree or dependency analysis is included in the context packet.
- No task assignment to an external agent or controlled GitHub write path exists.
- Partial scans are reported. They do not establish that the inventory is complete.


## Major workflow implementation — 2026-11-11

Implemented and CI-verified at source level: immutable-revision GitHub source inspection; persistent scan-run history and rename observations; safe partial-scan handling; source snapshots; scoped agent grants with expiry/revocation; authenticated owner/agent facade; target-revision task records; bounded local proposal workspaces; proposal digests, owner approval, expiry and revision checks; reconciliation-required state after uncertain adapter outcomes; versioned evidence-linked context packets.

Not yet complete: new APIs are not exposed as CLI or network commands; scan history is not wired into odp discover-github; no live inventory/source scan has run with the app token; task records are not unified with orchestration.TaskManager; no hard sandbox or external agent runtime exists; no production GitHub write adapter exists. Provider apply requires compare-and-swap. Workflow storage is single-host SQLite and its hash chain is not immutable against privileged DB access.

Latest verified implementation SHA: 5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4.


## Verified workflow integration — 2026-12-04

- `odp discover-github` records durable scan history with a one-way credential fingerprint, page counts, discovered items, warnings and complete/partial/failed status.
- `odp scan-history` exposes stored scan outcomes.
- `odp inspect-github` performs bounded static source inspection pinned to one immutable commit SHA; it never executes repository code.
- `--packet` writes a versioned evidence-linked context packet that grants no permissions.
- Failed/partial scans preserve the last known inventory and never infer deletion.
- The CLI integration passed 140 tests and smoke tests on Python 3.11 and 3.12 at `f06034137ecab83834f1b026711862e15e36d574`.
- Optional `odp consistency --workflow-db` now checks workflow grants, task target resources, source snapshots, scan items and proposal base revisions against the resource registry. The extended suite passed 142 tests on both Python versions at `fe8e507b2269338db26231b464a9c69872463e08`.
- No live inventory/source scan was run using the application's own runtime token.

### Remaining high-priority gaps

- Portfolio planning tasks and orchestration execution tasks still have separate stores and lifecycles.
- The consistency command reports drift but does not migrate or repair it.
- Portfolio task budget is stored but not enforced as execution spend.
- Production identity, protected key management, hard process isolation, production agent runtime, hosted API, scheduler, monitoring and deployment remain unavailable.


## Read-only agent handoff — 2026-12-04

- Source inspection derives languages, manifests, test paths and CI workflow signals from a bounded immutable commit.
- Context packet schema v2 includes test commands declared in CI/package scripts, setup hints based on manifests, and CI configuration evidence hashes.
- Packets explicitly report that no code or commands were executed, dependencies were not installed, and live CI status was not queried.
- CI verified 143 tests and CLI smoke tests on Python 3.11 and 3.12 at `7785439c01a30959b5f2319aaf13c204aee1971a`.


## SQLite schema guards and task-state boundaries — 2026-12-04

- SecurityStore and OrchestrationStore record schema version 1 and reject databases created by newer application versions.
- Existing version-0 databases are preserved and marked version 1 using the current compatible schema initializer.
- CI passed 145 tests and CLI smoke tests on Python 3.11 and 3.12 at `6f3971d413d2f9835f91a8d8bcceb691120288af`.
- Task-state boundaries are documented: portfolio planning/proposal tasks and executable orchestration tasks remain separate, with no implicit synchronization.
- A stable link and recovery-safe bridge between those task domains remain outstanding.
