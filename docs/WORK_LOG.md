# Project Work Log

This log records durable project milestones and handoff-relevant corrections. It is not a transcript of private chat.

## 2026-11-11 — Agent operating protocol

### Starting state
- `main` was verified at `5bc8e0440bb4535c6e13cdaea8145f8f6204cbe3`.
- The handoff had a canonical context, startup prompt and chronological log.
- It did not define a repeatable lifecycle for keeping those records current.
- `AGENTS.md` did not require agents to read or maintain the new continuity records.

### Actions
- Added `AGENT_OPERATING_PROTOCOL.md` with source-of-truth precedence, session start/end procedures, evidence levels, task states, failure investigations, decision records, recovery rules and stop conditions.
- Added `SESSION_STATE_TEMPLATE.md` for task scope, acceptance criteria, implementation mapping, risks, failed approaches, verification and handoff.
- Updated `AGENTS.md`, continuation context, startup prompt and documentation index.
- Updated README, AI handoff, project status and changelog.
- Corrected the continuation baseline to the verified starting SHA. The older implementation audit SHA remains historical.

### Verification boundary
- Documentation-only changes. No application code changed.
- No application tests were run for this documentation update.
- CI must be checked for the final commit SHA.

### Next task
Implement and verify the read-only, account-wide GitHub inventory. Do not add another documentation-only milestone unless a concrete gap blocks implementation.

## 2026-11-11 — Handoff completeness review

### Starting state
- `main` was verified at `e793fb287b916aa935586c6f3179c55569f4144c`.
- The repository already had a substantial documentation set, including agent rules, product specification, implementation audit, next-agent plan, setup, CLI, testing, data model, integration and threat model documents.
- The handoff and next-agent plan still contained a stale historical implementation baseline. The current SHA must always be fetched.

### Owner request
The owner asked whether a new AI agent could continue as if the chat session had never changed, and instructed that the repository be improved if the answer was no.

### Assessment
The existing docs were useful but not sufficient for a seamless handoff. The main gaps were:
- no single canonical continuation record;
- no copy-ready startup prompt;
- no durable session-level work log;
- insufficiently explicit context-transfer limits.

### Actions
- Added the canonical continuation context, startup prompt and this work log.
- Linked the artifacts from the handoff, plan, index and README.
- Clarified that historical audit SHAs are not current branch heads.

### Not done
- No application source code changed.
- No GitHub inventory feature implemented.
- No live account inventory scan performed.
- No credentials or private tokens inspected or recorded.
- No application tests run for the documentation-only update.

### Next task
Implement the read-only, account-wide GitHub inventory described in `NEXT_AGENT_PLAN.md` and `CONTINUATION_CONTEXT.md`.


## 2026-11-11 — Central hub product direction

### Owner request
The owner asked to make the repository sufficient for a new agent to continue without the previous chat, and to make this repository the central hub through which authorised agents can use and control other repositories.

### Repository inspection
- Verified starting `main`: `ec416cc504e5054606a04e51d40fdefe258c5a39`.
- Confirmed the repository has a Python package, CLI, SQLite-backed foundations, tests and a substantial handoff documentation set.
- Confirmed GitHub discovery still requires an explicit allowlist.
- Confirmed no live account-wide inventory, generated per-repository context packets or end-to-end cross-repository agent workflow is recorded.
- Latest CI at the starting SHA was successful: run [42890612730](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/42890612730).
- This review did not run application tests.

### Actions in this update
- Defined the central control-plane model, stable resource identity, project context packets, agent grants, task scope, multi-repository safety and acceptance gates.
- Updated product specification, architecture, next-agent plan, startup prompt, continuation context, status, README, index, handoff and mandatory agent rules.
- Clarified that repository context does not transfer credentials or provider permissions.
- Reframed the immediate work around complete GitHub inventory, followed by project intelligence and governed agent operations.

### Not done
- No application source code changed.
- No inventory or context-packet feature implemented.
- No agent was connected to other repositories.
- No credentials were accessed.
- No application tests were run for this documentation-only scope update.
- CI for the resulting commit must be checked before calling the documentation update verified.

### First implementation task
Inspect current discovery and registry code, then implement complete read-only account-wide GitHub inventory with pagination, stable identity, idempotency, rename detection and safe partial-scan handling.


## 2026-11-11 — First usable portfolio MVP workflow

### Implemented
- Made GitHub repository allowlisting optional. Omitting `--allow` requests every repository visible to the authenticated identity.
- Kept the explicit allowlist option for narrower scans.
- Added `repos-list`, `repos-show` and `context` CLI commands over the existing SQLite provider registry.
- Added metadata-only Markdown context generation with clear warnings about missing source analysis and permission boundaries.
- Added unit tests for unfiltered discovery and the local portfolio/context workflow.

### Verification boundary
- Code and tests were committed to `main`.
- CI status for the final implementation commit must be checked.
- No live inventory scan was run because no application runtime token was supplied.
- The context packet does not yet include source-tree, dependency, CI, issue or PR intelligence.
- No external agent execution or GitHub write capability was added.


## 2026-11-11 — Major portfolio workflow implementation

Code: src/odp_core/github_discovery.py adds immutable-revision inspection; src/odp_core/portfolio_workflows.py adds scan history, snapshots, grants, authenticated facade, task records, workspace materialisation, proposal approval/apply state and context packets; tests cover these workflows and truncated-tree denial.

Commits: 6ed6c7cc392c56a7ea6c4c44ae51622fcd04064b (initial workflow/source inspection); a694e0cdc4f21dd48aa719e2473a676621e3a3 (authenticated facade); 83fa12bd4da2f0b16056df746d9647cd083df152 (local workspaces); 5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4 (source inspection tests).

CI runs 43076851824, 43077059611, 43077209402 and 43077340052 passed for the respective commits. No live GitHub scan/source inspection was run. No CLI integration for the new scan ledger, hard sandbox, external agent runtime or production GitHub write adapter exists. Apply callback requires provider-side compare-and-swap.


## 2026-12-04 — Portfolio workflow and draft PR publishing

Added CLI commands for immutable source inspection, task creation/list/show/transitions, scoped grants, proposal submission, exact-digest approval and explicit GitHub draft-PR publishing. The GitHub adapter creates a commit on a fresh branch and opens a draft PR; it does not update the default branch, force-update an existing branch or merge.

Added tests for task lifecycle ownership/versioning, proposal publication confirmation, draft-only enforcement, stale base rejection, unsafe paths and no publication before approval. Updated the README, CLI reference and Getting Started guide with the workflow and its limitations.

Security boundary: local CLI owner IDs are labels, not authenticated principals. Use only in a trusted single-user environment. Hosted multi-user production use remains blocked on trusted identity, secret management, sandboxing, recovery/idempotency and stronger audit controls.

Verification status: code and tests were committed through GitHub file APIs. A local test run and CI result for the latest commit have not been verified in this execution.

## 2026-12-05 — Operational hardening batch

Read the source and docs before changing anything; the audit found several
working-but-wrong behaviours rather than missing features. Confirmed defects and
fixes:

- Lease expiry compared caller-local ISO text in `fleet_ops`; a live lease could
  be stolen through a non-UTC clock. Fixed by normalising to UTC.
- `odp consistency` crashed on the real registry schema; existing tests only
  passed because the fixture hand-built a table the production store never
  creates. Fixed the query, added schema preflight, and corrected the fixture.
- The interactive terminal's `show` and `context` commands passed `--repo`,
  which is not a CLI flag, so they never worked. Fixed and covered by tests.
- Local projects were recorded but hidden from portfolio views and
  unaddressable by `repos-show`/`context`. Fixed lookup and widening.
- `Settings.from_env()` was dead code and `odp serve` ignored
  `ODP_SERVER_TOKEN` via the CLI path. Both wired.

Added `state_machine`, `timeouts`, `diagnostics`, an error taxonomy, ADR 0008,
and CI static-analysis plus secret-gate steps. 159 → 203 tests, all passing
locally; ruff clean across `src`, `tests`, `tools`. No live provider call was
made. Hard sandbox, production identity and distributed coordination remain
absent and are recorded as such.



## 2026-12-16 — Main-only portfolio publication guard

- Added a regression test requiring both portfolio-sync jobs to run only from `main`.
- Added the same main-ref guard to discovery and publication. This prevents manual dispatch from a feature branch from publishing unrelated changes into a PR targeting `main`.
- The guard assertions passed against the updated YAML job structure. No GitHub Actions run was observable for the connector-created commits, so full CI verification remains pending.

## 2026-12-16 — Remove orphaned ULTRON Rust workspace from Hub

- Removed 74 tracked Rust source, manifest and test files across eight duplicated ULTRON crate directories, including both files under `crates/ultron-cdp`.
- The deleted files were a copied Rust workspace, not active Hub application components. The canonical Rust source remains in `tanushgargjanuary-bot/ultron`; no ULTRON repository files were deleted.
- Updated the historical Landlock task note to state that its old Hub paths are no longer current and that the canonical Rust source is in the ULTRON repository.
- No application database, registry, task state, audit data, secrets or external resources were modified.
- Verification boundary: GitHub's PR changed-file list confirms the CDP paths are deleted. The earlier PR CI run only performed YAML/TOML validation; continuity and relevant Hub tests must run against the corrected exact head. No local test run is claimed.

## 2026-12-20 — SQLite handle hygiene, core repo manifests, and HANDOFF workflow reconciliation

- Branch: `feat/hub-manifests-and-sqlite-hygiene` (off `origin/main`; did not touch PR #61 or `policy/ultron-base.cedar`).
- Fixed unclosed SQLite connections in `src/odp_core/security_store.py` (6 `with self._connect()` sites converted to `@contextmanager _connection()` closing in `finally:`), `src/odp_core/resource_registry.py` (`@contextmanager _connection()`), `src/odp_core/github_discovery.py` (`ResponseCache`/`BlobCache` context manager + init-error cleanup), `src/odp_core/cli.py` (`finally:` cache closure in `_discover_github` and `_inspect_github`), and 4 test files (`test_durable_security.py`, `test_orchestration.py`, `test_operations.py`, `test_security_regressions.py`).
- Added 15 schema-valid fail-closed `repos/*.yaml` manifests grounded in live GitHub metadata (Tier A=5, B=9, C=1; `Cybersecurity-Lab` strictly `LOCAL_ONLY` + `lab-isolated` with `allowed_destinations: []`), plus `tests/test_org_manifests.py` and `tests/test_sqlite_hygiene.py`.
- Reconciled `HANDOFF.md` against the 5 actual workflows in `.github/workflows/` and flagged retired workflow references (`remote-exec.yml`, `dispatch-bundle.yml`, `fetch-files.yml`, etc.), noting legacy `src/meta_tools/bridge.py` still references them.
- Local verification (Windows, Python 3.14):
  - Baseline: 551 tests, 2 failures, 40 errors (39 `WinError 32` + 1 Windows `fcntl` import in `test_bridge`), 45 skipped, 113 `unclosed database` warnings.
  - After: 559 tests, 2 failures (CRLF policy digest check + Python 3.14 vs 3.12 wheel pins), 1 error (`test_bridge` `fcntl`), 45 skipped, **0** `WinError 32`, 11 `unclosed database` warnings (test fixtures in `test_blueprint_contracts.py` and `test_registry_perf.py`).
  - Targeted suites (`test_discovery_cli`, `test_durable_security`, `test_operations`, `test_orchestration`, `test_security_regressions`): 50/50 passed.
  - Manifest & hygiene suites (`test_org_manifests`, `test_sqlite_hygiene`, `test_repo_manifest_contract`): 18/18 passed.
  - Repo gates: `check_secrets.py`, `check_workflow_hygiene.py`, `check_workflow_safety.py` exited `0`. `ruff` unavailable locally; check CI `validate-hub` on PR.
