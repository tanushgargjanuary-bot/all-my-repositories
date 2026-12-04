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


## 2026-12-04 — Portfolio workflow integration verified

### Scope delivered
- Exposed durable discovery scan history through `odp scan-history`.
- Wired GitHub discovery to record a one-way credential fingerprint, page counts, discovered resources, warnings and complete/partial/failed state.
- Preserved the last known inventory on failed scans; partial scans do not infer deletions.
- Exposed bounded immutable-revision source inspection through `odp inspect-github`.
- Added versioned evidence-linked JSON context packets with explicit no-authority semantics.
- Added tests for success, partial and failed scans, repeat-run behavior, bounded inspection, redaction and permission boundaries.

### CI repair
- Corrected a test that expected an uncaught `ValueError` even though the public CLI contract converts input errors to exit code 2 and writes a diagnostic to stderr.
- Added the missing stderr capture import in that test.
- Removed the unused pip cache option from CI. The project declares no runtime dependencies, so setup-python's cache step failed because the cache directory did not exist.

### Verification
- Final code/CI workflow head at verification: `f06034137ecab83834f1b026711862e15e36d574`.
- GitHub Actions run [47304410536](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304410536) passed on Python 3.11 and 3.12.
- Each matrix job passed all 140 unit tests and the CLI help smoke test.
- Follow-up task record: `docs/active/TASK-portfolio-workflow-integration.md`.

### Not verified
- No live application GitHub inventory scan or cross-repository source inspection was run; this execution did not have the application's own runtime credential.
- CI verifies code against mocks and local fixtures. It does not establish live provider completeness or production readiness.
- Production identity, protected key management, hard sandboxing, hosted execution and recovery remain outstanding.


## 2026-12-04 — Portfolio workflow consistency audit

### Implemented
- Added optional `--workflow-db` support to the existing read-only consistency command.
- Cross-checked portfolio agent grants and task target IDs against provider-neutral registry resources.
- Cross-checked source snapshots and scan items by provider-native identity.
- Checked proposals against parent task targets and exact base revisions.
- Reported malformed task target JSON as a finding instead of crashing.
- Preserved the original four-store command when the optional database is omitted.

### Verification
- Commit: `fe8e507b2269338db26231b464a9c69872463e08`.
- CI run [47304874963](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304874963) passed.
- Python 3.11: 142 tests passed; CLI smoke test passed.
- Python 3.12: 142 tests passed; CLI smoke test passed.

### Boundary
This is a read-only drift detector, not a task-store migration or repair mechanism. Portfolio planning tasks and orchestration execution tasks remain separate. Portfolio task budgets are not execution-cost enforcement.


## 2026-12-04 — Read-only agent handoff enrichment

### Implemented
- Added deterministic language, manifest, test-path and CI workflow signals to bounded source inspection.
- Extracted declared test commands from inline CI workflow steps and package scripts.
- Added setup hints grounded in manifest and lockfile presence, with explicit non-execution warnings.
- Added CI configuration evidence with immutable revision, blob SHA and content hash.
- Upgraded context packet schema to version 2.
- Added explicit verification state: static inspection only, no target code execution, no test commands executed and no live CI status query.
- Preserved redaction, byte/entry limits and no-authority semantics.

### Verification
- Commit: `7785439c01a30959b5f2319aaf13c204aee1971a`.
- CI run [47305376081](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47305376081) passed.
- Python 3.11: 143 tests passed; CLI smoke test passed.
- Python 3.12: 143 tests passed; CLI smoke test passed.

### Boundary
The packet supplies static evidence and declared commands. It does not run tests, install dependencies, query live CI or grant access.


## 2026-12-04 — SQLite schema version guards

### Implemented
- Added `SCHEMA_VERSION = 1` and `PRAGMA user_version` checks to SecurityStore and OrchestrationStore.
- Existing version-0 databases are opened using the current compatible DDL and marked version 1.
- Future schema versions are rejected before DDL; the stored version is preserved.
- Added tests for legacy database reopening, data preservation, version recording and future-version rejection.

### Verification
- Commit: `6f3971d413d2f9835f91a8d8bcceb691120288af`.
- CI run [47305734726](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47305734726) passed.
- Python 3.11: 145 tests passed; CLI smoke test passed.
- Python 3.12: 145 tests passed; CLI smoke test passed.

### Boundary
This is a forward-compatibility guard, not a general migration engine. No schema structure or data was migrated.
