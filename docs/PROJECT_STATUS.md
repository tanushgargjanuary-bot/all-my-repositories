# Project Status

**Status:** Local foundations exist. The central control-plane workflows are not complete.  
**Last reviewed:** 2026-11-11  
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

## Operational hardening update — 2026-12-05

The following are implemented and unit-tested locally (not live-verified against
any provider):

- Declared task lifecycle with terminal-state protection (`state_machine.py`).
- Adapter deadline enforcement and cooperative cancellation (`timeouts.py`).
- Structured, secret-safe JSON diagnostics (`diagnostics.py`) — diagnosis only,
  not an audit ledger.
- Unified `ODPError` taxonomy with a single CLI failure boundary.
- UTC-normalised lease timestamps in `fleet_ops` (fixes live-lease stealing).
- `odp consistency` runs against the real store schemas with actionable errors.
- Local projects are visible and addressable in `repos-list`, `repos-show` and
  `context`; the interactive terminal's `show`/`context` commands work.
- CLI applies `Settings.from_env()`; `odp serve` honours `ODP_SERVER_TOKEN`.
- CI now runs ruff static analysis and a committed-secret gate.

Still not delivered, unchanged: account-wide live inventory evidence, production
identity, hard sandbox/process isolation, distributed coordination, metrics and
alerting, unified task store across modules, and any production write adapter.
See [ADR 0008](decisions/0008-operational-hardening-batch.md) and
[LIMITATIONS.md](LIMITATIONS.md).


## 2026-12-16 — Restrict portfolio publication to main

- **Finding:** manual workflow dispatch from a feature branch could generate a registry snapshot from that branch and publish it as a PR against `main`, unintentionally including unrelated work.
- **Change:** both discovery and publication jobs now require `github.ref == 'refs/heads/main'`. Added a regression test for both job guards.
- **Verification:** the new test's guard assertions passed against the updated job YAML structure. The GitHub connector did not expose a workflow run for its commits, so the full repository test suite and CI remain unverified on this head.
- **Boundary:** no default-branch change or merge was performed.

## 2026-12-16 — Rust workspace ownership boundary

The Hub no longer carries a duplicate copy of ULTRON's Rust crates. The canonical Rust workspace lives in `tanushgargjanuary-bot/ultron`. The Hub retains its own Python application and its declarative/portfolio responsibilities. The PR removes 74 copied Rust files across eight crate directories, including both `crates/ultron-cdp` files. No files were deleted from the canonical ULTRON repository. This change remains on review PR #57; it has not been merged.

## 2026-12-20 — SQLite handle hygiene, 15 core repo manifests, and workflow reconciliation

- **SQLite handle hygiene (`src/odp_core/`):** Added a `@contextmanager` `_connection()` helper (always closing handles in `finally:`) in `security_store.py` and `resource_registry.py`, replacing non-closing `with self._connect()` blocks. Added `__enter__`/`__exit__` context-manager support and init-error cleanup to `ResponseCache`/`BlobCache` in `github_discovery.py`, and ensured `cli.py` closes both caches in `finally:` during `discover-github` and `inspect-github`. Wrapped unclosed `sqlite3.connect` calls in `test_operations.py`, `test_orchestration.py`, `test_durable_security.py`, and `test_security_regressions.py`. Verified on Windows (Python 3.14): `WinError 32` test errors dropped from **39 → 0**, and `unclosed database` warnings dropped from **113 → 11** (remaining 11 are test fixtures in `test_blueprint_contracts.py` and `test_registry_perf.py`).
- **Core repository manifests (`repos/*.yaml`):** Added 15 schema-valid, fail-closed manifests (`autonomy_level: 0`, `monthly_budget_inr: 0`, `tier0_allowlist: []`, `.github/workflows/**` protected) covering Tier A (5), Tier B (9), and Tier C (1), verified by `tests/test_org_manifests.py` via the canonical `repository_manifest_validator`. `Cybersecurity-Lab.yaml` enforces `LOCAL_ONLY` + `lab-isolated` containment with empty `allowed_destinations` (no fabricated IPs/endpoints). Noted `repos.toml` drift for `MinoCraft` (`PRIVATE` vs live GitHub API `public`) and `remote-dispatch.yml` vs `org.yaml` Tier A count (5) for `Cybersecurity-Lab`.
- **Handoff reconciliation (`HANDOFF.md`):** Replaced stale references to retired workflows (`remote-exec.yml`, `dispatch-bundle.yml`, `fetch-files.yml`, etc.) with the 5 active workflows in `.github/workflows/` (`ci.yml`, `portfolio-sync.yml`, `remote-dispatch.yml` stub, `repo-lifecycle.yml`, `rollout-standards.yml`), leaving historical delivery records annotated.
- **Protected file check:** `policy/ultron-base.cedar` was not modified.
- **Verification boundary:** Local Windows Python 3.14 ran 559 tests (`551` baseline + `8` new): 0 `WinError 32` errors; 1 pre-existing Windows-only `fcntl` import error (`test_bridge`); 2 pre-existing Windows environment failures (`test_the_shipped_policy_is_byte_stable` CRLF checkout and `test_pip_installs_from_the_pin_file_in_a_clean_environment` Python 3.14 vs CPython 3.12 pinned wheels). `check_secrets.py`, `check_workflow_hygiene.py`, and `check_workflow_safety.py` passed. `ruff` is not installed locally; Linux Python 3.12 CI (`validate-hub`) is the authoritative gate.
