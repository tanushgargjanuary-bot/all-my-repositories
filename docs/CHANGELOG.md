# Changelog

## 2026-11-11 — Read-only branch-protection preflight

- Added `odp check-branch-protection --repo OWNER/REPOSITORY`, which reads the default
  branch, classic protection settings and applicable ruleset metadata. It reports `ready`,
  `blocked` or `unverified`; requires an approving review, required checks, admin
  enforcement, and disabled force-push/deletion for a ready result.
- Ruleset-only settings are not mistaken for a pass. Permission failures are explicit.
  The command is GET-only and never authorizes, pushes, opens a PR, merges or deploys.
- Added failure-path tests for absent protection, incomplete/malformed rules, ruleset-only
  protection, denied permissions and bounded HTTP response handling.
- Local verification: 286 tests pass, coverage is 90.27%, Ruff/format/mypy/dependencies
  pass. Live check against this private repository was unverified because the configured
  GitHub integration cannot read branch-protection settings; it performed no writes.
- The prior pushed commit failed its remote coverage threshold. This commit clears the
  gate locally and passed GitHub Actions run
  [43444753173](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43444753173).

## 2026-11-11 — Usable portfolio intelligence workflow

- GitHub discovery now uses an existing `gh auth login` when `ODP_GITHUB_TOKEN` is unset,
  and emits setup guidance without including process output or the credential.
- Portfolio, scan-history and inspection commands share default SQLite paths under `./data`
  (or `ODP_DATA_DIR`); default local files are protected with restrictive permissions.
- Added `portfolio-summary` and bounded `inspect-portfolio`: inspect selected repositories
  at pinned revisions and write redacted, evidence-linked context packets plus an index.
  Packets label repository text as untrusted. No repository code or tests are executed.
- `scan-status` defaults to the latest scan identity, so operators do not need to guess an
  identity label. Updated the README, setup guide and CLI reference with the full workflow
  and the explicit-refresh/read-only boundaries.
- Two consecutive live GitHub CLI scans completed in this workspace: 26 repositories on
  each run, one page, zero warnings, and the second scan was current with no duplicates.
  Inventory and scan history are in ignored `data/` files; rerun discovery to refresh.
- Inspected all 26 repositories in the current inventory and generated packets; 25 were
  complete and one is explicitly incomplete due to bounded content limits. Eleven files
  had secret-shaped text redacted. No code or tests were executed in target repositories.
- Local verification: 270 tests pass with 90% total coverage; Ruff, format, strict mypy,
  dependency and whitespace checks pass. No remote CI result or independent code review
  is available for these uncommitted changes.

## 2026-11-11 — Owner-bound grant revocation

- Security review found that revocation audited the caller-supplied owner but updated a
  grant by ID alone. The update now also matches the grant creator in the same atomic SQL
  statement, preventing a different owner from revoking it.
- Added a service-level regression test: unauthorized revocation fails without changing
  access or appending a revoke audit event; the owning principal can still revoke.
- Local checks pass: 248 tests, 90% coverage, Ruff and strict mypy. CI for this uncommitted
  follow-up has not run.

## 2026-11-11 — Monotonic execution deadline enforcement

- Enforced task elapsed-time limits with a monotonic clock across slow adapter calls;
  wall-clock adjustments and frozen injected authorization time can no longer extend
  execution indefinitely.
- Rejected naive persisted deadlines before comparison, failing closed instead of raising
  an unhandled datetime error.
- Added deterministic timeout/reconciliation regression tests; 247 tests pass locally at
  the 90% coverage floor. Follow-up commit `97b5bd7` passed CI run [43162140328](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43162140328).

## 2026-11-11 — Quality hardening and enforced verification

- Added regression and adversarial coverage for execution authorization, approval replay,
  injected-clock deadlines, reconciliation, cross-store consistency, workflow scope and
  expiry, provider contracts, GitHub transport errors and repository inspection bounds.
- Fixed an execution deadline path that compared injected time with wall-clock time.
- Reached 245 passing tests and 90% total measured coverage; Ruff and strict source mypy
  pass locally.
- Added CI checks for formatting, lint, strict typing, the full suite and the 90%
  coverage floor.
- Added a current agent-readiness handoff and corrected the project status. Code commit
  `b545882` passed all gates in CI run [43159278615](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159278615); live provider behavior remains unverified.
- Refreshed workflow actions to current pinned Node 24 releases and fixed Ubuntu 24.04;
  the workflow-only follow-up commit `994e7ac` passed CI run [43159480897](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159480897).

## 2026-11-11 — Bounded immutable-revision source inspection

- Added `odp inspect-github OWNER/REPO`: pins the default branch to one commit SHA, reads a
  bounded tree and selected manifests, and persists an idempotent per-revision snapshot.
- Added `--packet` to emit an evidence-linked JSON context packet with per-file hashes,
  declared test commands, dependency manifests and CI workflow paths.
- Added `GitHubReadOnlyClient.default_branch_revision()` with SHA validation.
- Inspection facts now include `content_incomplete`, distinguishing policy exclusions
  (symlinks, submodules) from selected files that could not be read.
- Declared test commands are extracted statically from CI steps, Makefile targets and
  `package.json` scripts. Nothing is executed.
- Fixed `_test_commands` missing YAML `run:` steps.
- 16 new tests; 153 total passing.

## 2026-11-11 — Scan history, completeness and export CLI

- `discover-github --workflow-db` records persistent scan runs: status, pages actually
  fetched, discovered count, warnings and timestamps.
- Added `scans-list` and `scan-status`. Freshness is reported against the previous complete
  scan as `current`, `stale`, `no-baseline` or `running`.
- Added `repos-export` for JSON and RFC 4180-quoted CSV, to a file or stdout.
- Added `--include-stale` to `repos-list`; stale observations are hidden by default.
- Added exit codes 4 (record not found) and 5 (access denied).
- Failed scans are finalised as `partial`; a crashed scan is never left `running`.
- Rename reconciliation runs only between complete scans and never infers deletion.
- Credential scope in scan history is derived and non-secret; token values are never stored.
- Fixed `latest_scan` crossing the store boundary by reading registry tables.
- Fixed scan `pages` recording the configured ceiling instead of pages fetched.
- 16 new tests; 137 total passing.

## 2026-11-11 — Agent continuity operations

- Added an operating protocol for source-of-truth precedence, session startup and closure, evidence levels, failure investigations, decisions, recovery and stop conditions.
- Added a reusable active-task template with acceptance criteria, implementation map, risks, failed approaches, verification and handoff fields.
- Made continuity maintenance part of mandatory repository agent instructions.
- Updated the startup prompt, continuation context, README, index, handoff and project status.
- Recorded the verified starting SHA and CI evidence without claiming application tests were run.

## 2026-11-11 — Continuation handoff hardening

- Added a canonical continuation context with confirmed product direction, owner expectations, implementation reality, current priority and explicit context-transfer limits.
- Added a copy-ready startup prompt for a new AI coding agent.
- Added a durable work log to preserve handoff-relevant milestones without storing sensitive chat transcripts.
- Linked the continuation artifacts from the README, documentation index, AI handoff and next-agent plan.
- Clarified that historical audit SHAs are not current branch heads.

## 2026-11-11 — Documentation and AI handoff expansion

- Added a documentation index covering product, architecture, security, implementation, operations and decisions.
- Added a clean local setup guide with Windows, Linux and macOS activation instructions.
- Added a CLI reference based on the current argument parser and exit codes.
- Added testing and CI guidance, including test layers, security cases and exact-SHA verification.
- Added a conceptual data model and storage-boundary guide.
- Added an integration development guide with adapter contract, pagination, identity, persistence and test requirements.
- Added a threat model covering assets, trust boundaries, threats, controls and current security gaps.
- Added a main-only development workflow and updated agent instructions.
- Updated the README and AI handoff to route future agents through the new documentation.

## Earlier work

- Strengthened the shared discovery contract with strict provider slugs, deep-copied JSON metadata, bounded warnings, duplicate identity rejection and partial-state consistency checks.
- Added runtime adapter result validation and reusable conformance tests for GitHub and local filesystem adapters.
- Added an AI handoff document with product vision, architecture, security boundaries, exact continuation rules and ordered next steps.
- Updated architecture and implementation status to describe the enforced adapter boundary accurately.
- Added explicit local and GitHub discovery CLI commands. GitHub tokens are read from runtime environment variables, not command arguments.
- Made provider observation batch writes atomic and added protection against placing the local registry inside its scan root.
- Added a shared provider-neutral discovery contract and versioned SQLite registry.
- Added GitHub and local filesystem adapters that produce the same metadata-only observation format.
- Fixed exact-entry-limit handling in local discovery and removed unbounded directory sorting.
- Added registry, adapter and scanner edge-case tests.
- Added bounded, read-only local filesystem discovery. It requires an explicit directory root, skips symbolic links, returns metadata only and reports incomplete scans.
- Enforced a main-only contribution workflow. Routine changes are committed directly to `main`; feature and phase branches are not used.
- Added cross-store consistency checks and explicit operator-verified resolution for interrupted actions.
- Added local operator CLI for SQLite health, backup, backup verification and non-destructive restore.
- Added consistent SQLite online snapshots, versioned manifests, SHA-256 checksums and integrity checks.
- Documented operational and interface boundaries for Phases 6 and 7.


## 2026-11-11 — Central hub product direction

- Defined this repository as the intended central control plane for the owner's repositories and authorised agents.
- Added the central hub model for portfolio identity, project intelligence, agent context packets, scoped grants, task orchestration, multi-repository safety and release acceptance.
- Updated product, architecture, status, handoff, startup and execution documents.
- Clarified that agent access requires separate provider permissions and that the hub must not expose raw credentials.
- No application code or central-hub workflow was implemented in this documentation-only update.


## 2026-11-11 — First usable portfolio MVP workflow

- Added unfiltered read-only GitHub discovery for all repositories visible to the configured identity.
- Kept optional allowlist filtering.
- Added local portfolio list, search, detail and metadata-only context packet CLI commands.
- Added tests for unfiltered discovery and context generation.
- No agent delegation or GitHub write capability was added.
