# Project Work Log

This log records durable project milestones and handoff-relevant corrections. It is not a transcript of private chat.

## 2026-12-01 — Security-boundary and operability hardening

- Full repository review produced 15 ranked findings plus smaller defects; all were fixed,
  tested and documented in the same pass.
- Closed a real approval bypass: a grant's `automatic_actions` could exempt `merge` and
  other high-risk actions from human approval. Exemptions are now code-defined and
  intersected with the grant, and `put_grant` refuses unsafe rows (ADR 0007).
- Fixed disabled-agent resurrection on re-registration, `Authorization` forwarding on
  GitHub redirects, the `"\n" in login` control-character check, pre-dispatch failures
  holding resource locks, missing adapter retries, `consistency_check` querying a
  non-existent table, and redaction gaps.
- Made the documented workflow runnable from a clean checkout: `odp init`, `odp config`,
  `odp sync-security`, defaulted paths for `health`/`backup`/`consistency`, and a
  production guard for an implicit data directory.
- Added `Makefile`, pre-commit, editorconfig, CONTRIBUTING, LICENSE, ADR 0007, a Python
  matrix with pip caching and per-module coverage floors in CI, and corrected the
  documentation drift (CI timeout, test counts, status pages, index).
- Local result: 324 tests pass; 92% total coverage; `secure_authorizer` 100%,
  `security_store` 97%; ruff format/lint and strict mypy clean; `make check` green.

## 2026-11-11 — Grant-owner authorization review

- Manual security review found `PortfolioWorkflowStore.revoke_access` accepted an
  `owner_id` but did not constrain its UPDATE by the stored grant creator. A second owner
  could revoke someone else's grant using a known grant ID.
- Reproduced with a failing test, then changed the update to match `created_by` and added
  a service-level test for both denied cross-owner revocation and successful owner revoke.
- Local verification: 248 tests pass at 90% coverage; Ruff, strict source mypy, package
  dependency check and diff whitespace check pass. Current follow-up is uncommitted; no
  remote CI result exists yet. No live provider call was made.

## 2026-11-11 — Monotonic deadline regression follow-up

- Review found that task deadline checks compared the same captured wall-clock value
  before and after an adapter call, so a slow call could exceed its deadline undetected.
- Added monotonic elapsed-time enforcement and fail-closed validation for malformed
  naive persisted deadlines. The new tests cover timeout during adapter execution,
  reconciliation lock retention and malformed deadline rejection.
- Local verification: 247 tests pass; Ruff, formatting, strict source mypy and the 90%
  coverage threshold pass. Commit `97b5bd7` passed CI run [43162140328](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43162140328); no live provider call was made.

## 2026-11-11 — Quality hardening and regression coverage

### Work completed
- Added adversarial/property tests and extensive execution-service, provider-contract,
  operations, workflow and source-inspection boundary tests.
- Fixed execution deadline handling to use one injected clock consistently; extended
  agent status updates to support the injected time used by deterministic workflows.
- Reached a local quality baseline of Ruff clean, strict mypy clean for all 20 source
  files, 245 passing tests and 90% total coverage.
- Configured CI to enforce formatting, Ruff, mypy, the full suite and the 90% coverage
  floor. Added `docs/QUALITY_PLAN.md` and the missing `docs/AGENT_READINESS.md` handoff.

### Verification and limits
- Local commands pass in the isolated development environment; exact commands and results
  are recorded in `docs/QUALITY_PLAN.md`.
- Remote CI for the current worktree has not run. No live GitHub request or production
  write was made. Changes remain uncommitted at the time of this entry.
- Next: review the complete diff, commit to the active branch, and verify CI for that
  exact SHA; then resume the product sequence in `docs/NEXT_AGENT_PLAN.md`.

## 2026-11-11 — Phase A/B (second half): bounded immutable-revision source inspection

### Starting state
- Commit `4766246` wired the scan ledger and export into the CLI.
- `GitHubReadOnlyClient.inspect_repository`, `PortfolioWorkflowStore.store_snapshot` and
  `build_context_packet` existed as library APIs with no operator entry point.
- `docs/AGENT_READINESS.md` (landed on `main` during this session) named both halves as the
  first engineering milestone.

### Actions
- `GitHubReadOnlyClient.default_branch_revision()` resolves a branch to a validated 40-char
  commit SHA, so every later read is pinned and immutable.
- New `odp inspect-github OWNER/REPO` command: bounded tree read, selected-manifest read,
  snapshot persistence, optional evidence-linked JSON packet.
- Snapshot facts now include `dependency_manifests`, `ci_workflows`, `has_agents_md`,
  `has_readme`, `test_commands` and `content_incomplete`; packets surface these plus explicit
  unknowns.
- `_test_commands` extracts declared commands from CI `run:` steps, `Makefile` test targets
  and `package.json` `scripts.test`. Nothing is executed.
- Separated policy exclusions from read failures: symlinks and submodules no longer mark a
  snapshot incomplete, but a selected file that could not be read does (exit 3).

### Verification
- 153 tests pass (137 after the first commit, plus 16 new inspection tests).
- Inspection tests cover SHA pinning, symlink exclusion, truncated-tree rejection, entry-limit
  rejection, malformed SHA rejection, unknown repository without network calls, snapshot
  idempotency, packet evidence hashes, and a secret scan of the workflow database.
- End-to-end CLI run executed against a faked transport with separate registry and workflow
  databases; output inspected manually.
- No live GitHub API call was made.

### Failed approaches / notes
- First attempt counted every skipped entry as incompleteness, which made a normal symlink
  produce exit 3. Corrected by distinguishing policy exclusion from read failure.
- First `_test_commands` gate required the line to start with "test", so YAML `- run: pytest`
  steps were missed. Rewritten to handle workflow and Makefile syntax separately.
- `latest_scan` initially joined registry tables from the workflow database, which fails when
  the two stores are separate files. Moved to the owning store.

### Next task
Reconcile the split task/security stores (Priority 2 in `docs/AGENT_READINESS.md`). Also
required: an owner-authorised live scan to replace mocked verification.

## 2026-11-11 — Phase A/B: scan history, completeness and export wired to the CLI

### Starting state
- Working tree verified with `main` one commit ahead of the session branch; the source tree
  is identical between them, and only documentation differed. No source divergence existed.
- `portfolio_workflows.py` implemented scan runs, rename reconciliation, grants, tasks and
  proposals, but only tests imported it. `discover-github` persisted observations and threw
  away all scan level information, so an operator could not tell a complete scan from a
  partial one after the fact.

### Actions
- Added `PortfolioWorkflowStore.latest_scan` (status, real page count, freshness relative to
  the previous complete scan) and extracted `_reconcile` so rename logic is reusable and
  testable.
- Added `WorkflowError` / `InputError` hierarchy; input-validation failures stay `ValueError`
  subclasses, so existing callers are unaffected.
- `GitHubDiscoveryAdapter` now exposes `pages_fetched`; `DiscoveryResult` gained
  `identity` and `pages_fetched` with defaults, preserving positional compatibility.
- `GitHubReadOnlyClient.credential_identity()` derives a non-secret scope string from token
  shape and allowlist. The token value is never stored.
- CLI: `--workflow-db` on `discover-github`, `scans-list`, `scan-status`, `repos-export`,
  `--include-stale` on `repos-list`. Exit codes 4 (missing record) and 5 (access denied)
  added.
- Failed discovery is finalised as `partial` in a `finally`-style handler so no run is left
  `running`.
- Fixed a boundary violation found by the new tests: `latest_scan` initially queried
  `provider_resources` from the workflow database. Inventory totals now come from
  `ProviderRegistry` in the CLI layer.
- Fixed an accuracy defect: scan `pages` previously recorded the configured ceiling rather
  than pages actually fetched.

### Verification
- `PYTHONPATH=src python -m unittest discover -s tests` → 137 tests, all passing
  (121 pre-existing + 16 new).
- New tests cover complete-scan history, rename reconciliation, partial-scan refusal to
  reconcile, rate-limit partials, crashed-scan finalisation, freshness, JSON/CSV export with
  embedded punctuation, stale filtering, unknown-identity exit code, and a secret-scan of the
  workflow database.
- An end-to-end CLI run with two separate databases was executed and inspected.
- No live GitHub API call was made. Live inventory remains unverified.

### Next task
Verify a live account-wide scan with the owner's own read-only token, then begin Phase C
intelligence (README and manifest facts into the context packet). Do not claim live
verification until it is performed.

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

## 2026-11-11 — First-run portfolio workflow and local verification

### Implemented
- Added GitHub CLI credential fallback: use `ODP_GITHUB_TOKEN` when configured, otherwise
  retrieve the user's `gh auth login` credential without logging or persisting the token.
- Added shared default portfolio and workflow database paths under `./data`, configurable
  through `ODP_DATA_DIR`; existing explicit `--db` flags remain available.
- Added a regression for `discover-github` using mocked `gh` authentication, default
  database creation, and subsequent `repos-list` against the same inventory.
- Updated README, getting-started instructions and CLI reference to explain connection,
  discovery, defaults and the read-only/no-auto-sync boundary.
- Fixed Hypothesis settings placement in property tests so the suite runs under both the
  configured unittest CI command and pytest.

### Verification
- CI-equivalent local run: 256 tests passed; coverage is 90%.
- Ruff lint and format checks, strict mypy (20 source files), `pip check`, and
  `git diff --check` passed. CLI help confirms the defaults.
- Ran `odp discover-github` twice through the authenticated GitHub CLI. Both scans
  completed with 26 repositories on one page and no warnings; `repos-list` returned the
  same count, the repeat created no duplicates, and `scan-status` reported the latest scan
  complete/current. Generated databases are ignored under `data/`.
- The changes are uncommitted and no remote CI result is available. A separate connected
  code-review tool is unavailable; this work received a local diff and quality-check review.

## 2026-11-11 — Portfolio status, bulk context and private local files

### Implemented
- Added `odp github-status` to verify the configured GitHub credential with a read-only
  `/user` request and report the login and provider-reported scopes without printing the
  token.
- Added `odp portfolio-summary` for repository visibility/archive/freshness, latest scan,
  source-inspection coverage and inspection freshness.
- Added bounded `odp inspect-portfolio`: selects up to 100 indexed repositories, pins each
  inspection to a commit, writes redacted evidence-linked context packets and an index,
  reports failures/content limits, and never runs repository code. Packets explicitly mark
  fetched repository text as untrusted.
- CLI-created files now use a restrictive umask. The default POSIX `data/` directory and
  SQLite files are owner-only; `/data/` is ignored so local private inventory and packets
  are not committed accidentally.

### Live verification and quality
- Two metadata scans via authenticated `gh` completed with the same 26 repositories, one
  page, zero warnings. `scan-status` reported the latest scan complete/current.
- Inspected all 26 repositories and generated packets. No repo code or tests were run. One
  packet is partial due to the safe file/byte limits; 11 repository files had
  secret-shaped values redacted. `portfolio-summary` reported 26 current snapshots and one
  incomplete inspection.
- Full suite: 270 tests passed; 87 subtests passed; total coverage 90%. Ruff, format,
  strict mypy, dependency check and `git diff --check` passed. Follow-up adversarial tests
  cover rate-limit batch stopping, incomplete packet truthfulness, GitHub response-size
  caps and rejection of symlinked default data paths. Changes remain uncommitted; remote CI
  and a separate independent code review are not available in this session.

## 2026-11-11 — Branch-protection preflight for future cross-repository work

- Added the read-only `odp check-branch-protection --repo OWNER/REPOSITORY` command. It
  resolves the default branch, reads classic protections and ruleset visibility, and only
  reports `ready` when review, status-check, admin-enforcement, no-force-push and
  no-deletion requirements are demonstrated. Ruleset-only protections remain unverified.
- The report explicitly says writes are disabled. It neither authorizes an action nor
  changes GitHub. Permission failures are fail-closed, with a distinct access-denied exit.
- Added tests for ready/blocked/unverified states, malformed provider data, ruleset-only
  responses, authorization denial and bounded HTTP response handling.
- Local result: 286 tests pass; total coverage 90.27%; Ruff, formatting, strict mypy,
  dependency and diff checks pass.
- Live read-only probe of this private repository returned `branch_api_protected: false`
  but denied access to protection details. The command reported `unverified` (exit 5),
  correctly did not infer safety, and made no write.
- The previous pushed tip failed the remote coverage floor. Commit `20704e6` clears it;
  GitHub Actions run [43444753173](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43444753173)
  passed every configured gate.

## 2026-11-11 — Reject secret-shaped proposal content

- The next cross-repository workflow slice rejects proposed patch contents that match
  the repository's existing secret-shaped-content patterns before database persistence
  or local workspace materialisation. Error text does not include the matching value.
- Added regression coverage for both entry points and documented the limits: pattern
  checks are a guardrail, not a comprehensive secret scanner; no provider writes were
  added or enabled.
- Verification is pending GitHub Actions for the pushed commit. Per owner preference,
  quality tests are not being run in a terminal; use the repository Actions GUI to inspect
  automated checks.

## Preserved from the orphaned `main` commit

`origin/main` is a single root commit (`947dd00`, 2026-11-12) with no common ancestor
with this lineage: it is a snapshot pushed from a working copy that was behind, so its
files are older (`cli.py` 244 lines vs 1152; 11 test modules vs 19). The two sections
below are the only text it carried that this branch does not, so they are kept here for
history. **They are superseded** — several of their "not implemented" statements became
false when scan history, source inspection and the CLI workflows were wired up, which is
what this branch's [CHANGELOG](CHANGELOG.md) records.

### Current implementation addendum — 2026-11-11 (superseded)

Latest verified source commit: 5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4.

New module src/odp_core/portfolio_workflows.py provides persistent scan history, stable-ID rename observations, safe partial-scan semantics, source snapshots, scoped agent grants, authenticated owner/agent facade, exact-revision task records, bounded local proposal workspaces, proposal digests, owner approval, expiry, revision checks, uncertain-outcome reconciliation and versioned context packets. GitHubReadOnlyClient.inspect_repository performs bounded static inspection at one immutable revision.

CI run 43077340052 passed for the exact commit. APIs are library interfaces, not CLI/hosted workflows. Scan history is not wired into odp discover-github. No live scan was run. No external agent runtime, hard sandbox or GitHub write adapter exists. The apply callback requires provider-side compare-and-swap. Workflow storage is single-host SQLite and audit is not immutable against privileged access.

Next: integrate scan ledger and source snapshots into CLI; add trusted operator interfaces; unify task state/cost accounting with orchestration.TaskManager; harden workspace isolation; implement GitHub writes only with provider-side concurrency guarantees.


### 2026-11-12 — Fresh-agent readiness correction (superseded)

The older sections above contain historical snapshots and some outdated next-priority statements. For current agent handoff, use this precedence: latest source/tests on main, AGENTS.md, docs/AGENT_READINESS.md, docs/AGENT_OPERATING_PROTOCOL.md, then the refreshed docs/NEXT_AGENT_PROMPT.md and docs/NEXT_AGENT_PLAN.md. Historical SHAs in this file are not current-head claims.

Current implementation reality: GitHub metadata discovery and portfolio CLI commands exist. Immutable-revision source inspection and scan/grant/task/proposal workflows exist as library APIs. Scan history is not connected to discover-github. The new workflow APIs are not exposed through CLI or network service. Task state is split across PortfolioWorkflowStore, orchestration.TaskManager and SecurityStore. No live application scan, external agent runtime, hardened sandbox or production GitHub write adapter exists. See docs/AGENT_READINESS.md for the complete boundary.

First engineering priority: connect the scan ledger and immutable source snapshots to a usable, trusted CLI workflow. Preserve partial-scan safety. Then reconcile the task/security stores. Do not add more orchestration layers before these workflows work end-to-end.
