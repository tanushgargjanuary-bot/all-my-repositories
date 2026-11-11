# Implementation Audit — Reality Check

**Audit date:** 2026-11-11  
**Audited branch:** `main`  
**Audited commit:** `1488edd31515edb24c31e7ed536dab6c9c5bcd9d`  
**Purpose:** Give a new agent an honest view of what exists, what works at unit-test level, and what is not a usable end-to-end product.

> This is a source-tree and documentation audit. It is not a complete line-by-line security review, a live integration test, or proof that every subsystem works in a real deployment. Re-check the current branch before relying on this snapshot.

## 1. Executive finding

The repository contains substantial Python implementation. It is not just Markdown and empty folders. However, it is also not the finished digital operations platform described in the vision.

The implementation is mostly a **local Python library and CLI with SQLite stores, policy/task foundations, read-only discovery adapters, and unit tests**. It has no web dashboard, no network API, no production identity service, no connected always-on GitHub sync, no live account inventory, no production agent runtime, and no production write integrations.

The key delivery failure was sequencing: architecture, security foundations, contracts and local subsystems received attention before a complete user-visible workflow was delivered.

The next agent must optimise for working end-to-end outcomes. Do not add another abstract framework unless a real workflow needs it.

## 2. What is present in the source tree

The audited tree contains these implementation modules under `src/odp_core/`:

| Module | What the code is for | Honest status |
|---|---|---|
| `cli.py` | Local command-line entry points | Implemented local CLI. Not a GUI or hosted service. |
| `config.py` | Configuration handling | Foundation; inspect exact settings before extending. |
| `models.py` | Shared data models | Implemented model layer. |
| `policy.py` | Deterministic policy checks | Local policy foundation. Not a complete deployed identity/security service. |
| `secure_authorizer.py` | Durable authorisation and approval checks | Local authorisation component. Depends on trusted caller identity and external key handling. |
| `security_store.py` | SQLite grants, approvals and audit records | Local persistence. Does not provide host authentication or protected key lifecycle. |
| `audit.py` | Audit-related functionality | Local audit support; hash chaining is not immutable against privileged database access. |
| `resource_registry.py` | Legacy GitHub-oriented resource registry | Exists. Kept separate from provider-neutral registry. |
| `github_discovery.py` | GET-only GitHub metadata client | Implemented with explicit repository allowlist, token, bounded pagination and partial-result reporting. Not a complete account-wide inventory workflow because of allowlist filtering. |
| `local_discovery.py` | Local filesystem metadata scanner | Implemented bounded metadata scan. Not a hardened sandbox. |
| `provider_contracts.py` | Provider-neutral observation and batch contracts | Implemented and tested contract. Does not itself discover resources. |
| `discovery_adapters.py` | GitHub and local provider adapters | Implemented adapter wrappers. |
| `provider_registry.py` | Provider-neutral SQLite registry and batch persistence | Implemented local persistence. It stores only what an adapter discovers and submits. |
| `project_intelligence.py` | Evidence-backed profile, knowledge and relationship store | Implemented foundation. Profiles explicitly leave purpose, architecture, test health and security health unknown when there is no evidence. No repository source analysis is implemented here. |
| `orchestration.py` | Agent registry, tasks and controlled execution foundation | Substantial local task/execution framework. Not a production agent runtime, sandbox or provider-write service. |
| `operations.py` | Health, backup, verify, restore, consistency and interrupted-action resolution | Local single-host operations. No remote backup or alerting. |
| `errors.py` | Shared error definitions | Support module. |

Tests present at the audited tree include adapter contract, discovery CLI, durable security, GitHub discovery, local discovery, operations, orchestration, policy/configuration, project intelligence and provider registry tests.

The existence of a module or passing unit test does **not** prove the feature is connected to a complete user workflow.

## 3. User-visible workflows: actual state

| Workflow | State | Evidence / gap |
|---|---|---|
| Install Python package | Available | `pyproject.toml` defines the package and CLI. Re-test install from clean environment. |
| Run CLI help | Available | CLI parser exists. Re-run `odp --help`. |
| Discover selected GitHub repositories | Implemented locally | Requires token, explicit allowlist and local invocation. |
| Discover every accessible repository | Not delivered as a usable product workflow | Client calls `/user/repos`, but filters results through an explicit allowlist. No live inventory scan has been recorded. |
| Persist discovered metadata | Implemented locally | Provider-neutral SQLite registry accepts validated batches. |
| View/search all discovered repositories in a useful portfolio view | Incomplete | No dashboard; inspect CLI read/list coverage. No populated live inventory is established. |
| Discover local folders | Implemented locally | Explicit root, bounded metadata scan; not automatic across the machine. |
| Analyse source trees and architecture | Not implemented | Project profiles keep architecture unknown without evidence. |
| Analyse dependencies, test health, CI and security | Not implemented as automated analysis | No evidence-backed analyzers or live CI aggregation workflow. |
| Maintain project knowledge | Partial foundation | SQLite knowledge entries and typed relationships exist; no polished knowledge interface. |
| Register agents and create tasks | Local foundation | No production identity integration or agent runtime. |
| Execute safe local adapter actions | Framework exists | Must inspect execution wiring and tests. No production provider write adapter or sandbox. |
| Delegate tasks to external AI agents | Not delivered end-to-end | No reliable provider-neutral agent connector/runtime is established. |
| Backup and restore local stores | Implemented locally | Verify actual CLI paths and test restore. Not remote disaster recovery. |
| Network API / web dashboard | Not implemented | Explicitly deferred. |
| Scheduled sync / background worker | Not implemented | No scheduler or worker. |
| Continuous monitoring and alerts | Not implemented | No alert delivery or persistent monitor. |

## 4. GitHub access: exact distinction

There are three separate access contexts. Do not confuse them.

1. **ChatGPT's connected GitHub integration:** This is the access available to an AI agent in its own environment. It does not automatically pass credentials into this application.
2. **The application’s GitHub client:** `GitHubReadOnlyClient` requires a token and an explicit allowlist. It uses GitHub's API from the machine running the CLI.
3. **The registry:** The registry is only a local database. It does not connect to GitHub by itself. It stores observations that a discovery adapter has already collected.

The GitHub client requests `/user/repos` with pagination and filters returned repositories against the configured allowlist. This means it can enumerate pages but only retains repositories named in the allowlist. This is not an unrestricted account inventory.

No live GitHub inventory scan has been recorded in the project history. Do not claim that the user's repositories are linked, imported, indexed or monitored.

## 5. Known constraints and risks

- Host authentication is not implemented. A trusted host must derive actor identity from a verified session or workload identity.
- HMAC key storage and rotation are external responsibilities.
- The audit hash chain is not immutable against a privileged database administrator.
- SQLite is single-host. Do not describe it as distributed coordination.
- Adapter timeouts/cancellation are cooperative. They do not provide hard process isolation.
- There is no production sandbox for untrusted agent code.
- No production provider write adapter or production credentials exist.
- No secret manager is included.
- No live GitHub account inventory scan has been run.
- GitHub discovery is metadata-only. It does not clone repositories or inspect source code.
- Local discovery is metadata-only, bounded and symlink-aware, but not hardened against all filesystem races.
- All discovered resources remain disabled.
- The provider-neutral registry is separate from the legacy GitHub registry. No destructive migration has been performed.
- No network API, dashboard, scheduler, background worker, remote backup or alert service exists.
- A passing unit test is not proof of live provider compatibility or production readiness.

## 6. Documentation defects to correct

Some older documentation is stale or contradictory. In particular, the prior `docs/LIMITATIONS.md` says that no application code, policy engine, discovery, agent or backup implementation exists. That statement is false for the audited commit. The current source contains these local implementations.

The opposite mistake is also possible: documents describing a phase as implemented can make it sound production-ready. The correct wording is **local implementation exists; deployment, identity, live integration and production safety may not exist**.

Use this audit and the current source as the baseline. Update stale status claims when code changes.

## 7. Audit completion criteria

A future audit should:
- inspect every module and public CLI command;
- run all unit tests from a clean environment;
- run each CLI command against disposable temporary databases;
- perform a live read-only GitHub discovery with the owner's explicit approval and narrowly scoped credential;
- verify pagination and private-repository access;
- inspect actual persisted records;
- test a second scan for idempotency and update behaviour;
- test partial scans and rate limits;
- verify all user-facing workflows from input to visible output;
- distinguish unit-tested, integration-tested, manually verified and unverified capabilities.

Until that work is complete, treat this document as a bounded source-tree audit, not a production certification.


## 8. Portfolio MVP follow-up audit — 2026-11-11

The current branch now adds the following usable local workflows:
- `GitHubReadOnlyClient` accepts no allowlist to discover all repositories returned by `/user/repos`, or an explicit allowlist to narrow the result.
- Pagination is followed through GitHub's `Link` header, with a configurable page ceiling.
- Page-limit and rate-limit outcomes are partial. Malformed repository entries and invalid provider IDs are also marked partial.
- `odp discover-github` persists observations to the provider-neutral SQLite registry. Omit `--allow` for account-visible discovery.
- `odp repos-list`, `odp repos-show` and `odp context` provide local portfolio list/search, detail and metadata-only Markdown context generation.
- Tests cover unfiltered discovery and the local portfolio/context workflow.

### Still not proven or implemented
- No live account-wide scan was run by the application with its own runtime token.
- The default scan ceiling is 10 pages (up to 1,000 entries). The operator must raise `--max-pages` for larger inventories and inspect the partial flag.
- The current registry does not persist explicit scan-run history or prove a full scan over time.
- No source-tree, dependency, architecture, CI, issue or PR intelligence is included in the context packet.
- No task UI, external agent runtime, scoped remote agent gateway or GitHub write path is implemented.
- No rename history or deleted-resource reconciliation is implemented. Partial scans do not infer deletion.

### Verification
CI run [43032403181](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43032403181) passed for commit `b5aa0a3ab47845651dafce51cc8dbf9f58f8bf55`. A later defensive change marks malformed entries as partial and requires CI verification for the latest head.


## 9. Phase A/B wiring audit — 2026-11-11

### What changed
`portfolio_workflows.py` was implemented but effectively unreachable: only
`tests/test_portfolio_workflows.py` imported it. `discover-github` persisted observations and
discarded all scan-level information. The CLI now wires the workflow layer end to end.

### Workflow map (input → adapter → policy → storage → output → tests)

| CLI command | Adapter | Storage | Output | Tests |
|---|---|---|---|---|
| `discover-github --workflow-db` | `GitHubDiscoveryAdapter` | `ProviderRegistry` + `PortfolioWorkflowStore.scan_runs/scan_items` | JSON summary with `scan` block | `test_portfolio_scan_history.py` |
| `scans-list` | none | `PortfolioWorkflowStore.scan_history/latest_scan` | JSON list | same |
| `scan-status` | none | `PortfolioWorkflowStore` + `ProviderRegistry` (totals) | JSON + exit 0/3/4 | same |
| `repos-export` | none | `ProviderRegistry.list_resources` | JSON or CSV file/stdout | same |
| `repos-list --include-stale` | none | `ProviderRegistry.list_resources` | JSON | same |

### Honest status per capability

- **Complete vs partial detection:** implemented and unit-tested with a faked transport.
  Not verified against the live GitHub API.
- **Rename reconciliation:** implemented between complete scans only, keyed on stable
  provider ID. Unit-tested. Not verified live.
- **Deletion reconciliation:** not implemented, deliberately. Unseen resources are never
  deactivated or removed.
- **Crash safety:** a failed scan is finalised as `partial`; a `running` row can only exist
  while the process is alive. Unit-tested.
- **Secret hygiene:** scan history stores a derived non-secret identity string. Unit-tested
  by scanning the database bytes for the token.
- **Export:** JSON and RFC 4180 CSV. Unit-tested including embedded commas and quotes.
- **Freshness:** 24-hour registry window; stale rows hidden by default in list and export.

`docs/AGENT_READINESS.md` (added to `main` during this session) names wiring the scan ledger into `discover-github` as the first engineering milestone; this work implements that half of it. The remaining half — a bounded source-inspection command — is tracked in `docs/NEXT_AGENT_PLAN.md`.

### Verification
- Full suite: 137 tests passing (`PYTHONPATH=src python -m unittest discover -s tests`).
- No live GitHub call was made in this session. No network request was issued.
- CI status for this commit must be verified in GitHub Actions before it is described as
  green. See `docs/PROJECT_STATUS.md` section 11 for the remaining gaps.
