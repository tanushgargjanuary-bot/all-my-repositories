# Project Status

**Status:** Local foundations exist. The central control-plane workflows are not complete.  
**Last reviewed:** 2026-11-11  
**Base of this session's work:** branch from `5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4`
(source tree identical to `main@7d12d16`); `origin/main` moved to `947dd00` with
documentation-only changes during the session.  
**Authoritative handoff document:** `docs/AGENT_READINESS.md`.  
**Note:** other documents in this tree cite SHAs (`1488edd`, `ec416cc`, `b5aa0a3`,
`5bc8e044`) that are not present in this repository's history. Fetch `main` and use the git
log; do not treat a documented SHA as the current head.  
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


## 11. Phase A/B workflow wiring — 2026-11-11

The portfolio workflow layer (`portfolio_workflows.py`) previously existed only as a library.
Its scan-history API was reachable only from tests, and the CLI rewrote discovery from scratch
each run. The following operator workflows are now wired end to end:

- `discover-github --workflow-db` records every scan run (status, pages actually fetched,
  discovered count, warnings, start/finish times) in a separate workflow database.
- Failed scans are finalised as `partial`. A crashed scan is never left `running`, so it can
  never be mistaken for a usable baseline.
- Rename reconciliation runs only between complete scans, compares by stable provider ID and
  never infers deletion. A partial scan reconciles nothing.
- `scans-list` and `scan-status` expose history, completeness and freshness without requiring
  direct SQLite queries.
- `repos-export` writes JSON or RFC 4180-quoted CSV to a file or stdout.
- `repos-list` and `repos-export` hide stale observations unless `--include-stale` is passed.
- Scan history stores a derived, non-secret credential scope (for example
  `pat|all-accessible`), never the token. This is covered by a test that scans the database
  file for the secret.

### Bounded source inspection — delivered 2026-11-11

- `odp inspect-github OWNER/REPO` resolves the default branch to one commit SHA, then reads a
  bounded tree and selected manifests pinned to that SHA.
- Snapshots persist in the workflow store keyed by `(provider, native ID, revision)` and are
  idempotent for a repeated revision.
- `--packet` writes a JSON context packet with per-file evidence hashes, declared test
  commands, dependency manifests, CI workflow paths, repository-instruction presence,
  explicit unknowns and a no-authority statement.
- Truncated or oversized trees are rejected before persistence. Symlinks and submodules are
  excluded and reported. Repository code is never executed.

### Still not implemented or not proven
- No live account-wide scan has been run with the application's own runtime token. All new
  tests replace only the HTTP transport; no network call is made.
- Scan history and the resource registry are separate databases by design. `scan-status`
  reads inventory totals from the registry through `ProviderRegistry`, not by joining stores.
- No scheduled/background scan. Scans are operator-invoked only.
- No deletion reconciliation at all, by design. A repository removed upstream stays in the
  inventory as an outdated observation until an operator decides otherwise.
- `context` remains metadata-only. Rich source intelligence goes through `inspect-github`.
- Declared test commands are extracted textually, not verified. No test is run.
- No issue/PR/commit-history intelligence, no cross-repository dependency graph, no
  language scoring beyond manifest presence.
- `inspect-github` has not been run against the live GitHub API; every test replaces the HTTP
  transport.
