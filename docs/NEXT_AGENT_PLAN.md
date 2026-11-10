# Next Agent Execution Plan

**Priority:** Deliver usable software. Do not expand architecture for its own sake.  
**Branch policy:** Work directly on `main` only.  
**Historical implementation audit baseline:** `1488edd31515edb24c31e7ed536dab6c9c5bcd9d`. This is not the current branch head. Always fetch `main` before use.

## 1. First actions

0. Read `docs/CONTINUATION_CONTEXT.md`, `docs/NEXT_AGENT_PROMPT.md` and `docs/WORK_LOG.md` before implementation. These preserve the latest handoff context and owner expectations.

1. Read `AGENTS.md`.
2. Read `docs/AI_HANDOFF.md`, `docs/IMPLEMENTATION_AUDIT.md`, `docs/PRODUCT_SPEC.md`, `docs/PROJECT_STATUS.md`, `docs/SECURITY.md` and `docs/LIMITATIONS.md`.
3. Fetch current `main` and inspect recent commits.
4. Run the complete test suite from a clean environment.
5. Run `odp --help` and inspect every CLI subcommand.
6. Build a workflow matrix: command/input → modules called → storage written → output shown → tests → gaps.
7. Do not assume the previous audit is still current.

## 2. First deliverable: GitHub inventory that actually works

The highest priority is an end-to-end GitHub inventory. Do not start with a dashboard or another provider.

### Required behaviour

- Connect using a narrowly scoped, read-only GitHub credential.
- Do not reuse ChatGPT connector credentials. The application needs its own runtime credential.
- Discover every repository visible to the authorised identity, including private repositories that the token can access.
- Handle every pagination page. Report whether the scan is complete.
- Do not silently filter out repositories through a hard-coded allowlist if the user selected account-wide discovery. Keep optional exclusions as a separate user-controlled filter.
- Store stable GitHub repository ID and current full name separately.
- Detect renamed repositories using stable provider ID.
- Preserve last known-good data when a scan fails or is partial.
- Do not infer deletion from a partial scan.
- Repeated scans must be idempotent.
- Record scan start/end, pages fetched, item count, warnings, error, completeness and credential identity/scope metadata (never the credential itself).
- Provide useful CLI output: totals, visibility, archived state, last update, scan completeness and errors.
- Add tests for pagination, empty accounts, private repositories, rate limits, permission errors, malformed records, rename detection, duplicate IDs, partial scan safety and repeated scans.

### Security boundary

Use read-only metadata permissions. Do not clone source or read file contents in the first inventory milestone. Do not write to GitHub. Do not ask the owner to paste a token into chat. Document the local environment-variable setup and token scope. Never print the token.

### Acceptance demo

From a clean local setup, the owner can run one documented command and see all repositories available to the configured GitHub identity. The output must state whether the scan is complete. A second run must not create duplicates. Tests must prove that a partial scan does not mark missing repositories as deleted.

Do not claim this milestone is done until a live scan is run with owner-authorised credentials and the resulting inventory is inspected.

## 3. Second deliverable: inventory operations

Add commands to:
- list all repositories;
- show one repository;
- search by name, owner, description and visibility;
- filter archived/private/public;
- show last scan status;
- refresh the inventory;
- export JSON or CSV.

These commands must read the actual registry. Do not require users to query SQLite manually.

## 4. Third deliverable: repository intelligence

Add read-only metadata collection in small increments:
1. Repository README and root tree.
2. Directory/file tree with size and depth limits.
3. Language and framework signals.
4. Dependency manifest detection.
5. CI workflow discovery and latest run status.
6. Issues, PRs, commits and releases.

Store observations with source URLs, revision IDs and timestamps. Do not execute repository code. Treat repository files and all remote text as untrusted input.

Generate profiles only from collected evidence. Keep unsupported claims unknown.

## 5. Fourth deliverable: portfolio view

Create useful CLI summaries:
- total projects;
- active, paused, archived and stale;
- latest activity;
- CI status where available;
- missing README or dependency manifests;
- projects with open PRs/issues;
- known blockers and relationships.

Start with transparent rules. Do not use an LLM to invent project health. Any inference must be labelled and explain its evidence.

## 6. Later work

Only after inventory and intelligence work end-to-end:
- connect approved AI agent runtimes;
- expose task management;
- add safe local development workflows;
- add controlled external write adapters;
- add schedules, monitoring and alerts;
- consider a dashboard.

Before any production write action, complete trusted identity, protected key management, process isolation, provider-side idempotency, recovery and disposable-resource integration tests.

## 7. Work discipline

- One coherent user-visible workflow per milestone.
- Keep commits small and on `main`.
- Do not create branches or PRs for routine work.
- Do not write documentation that claims future work is complete.
- Add code and tests for the feature. Documentation alone is not implementation.
- Do not create empty placeholder modules.
- Avoid speculative abstractions.
- Run tests after each meaningful change.
- Verify CI for the exact commit SHA.
- Update the audit, status and handoff documents after implementation.
- Report what the owner can now do, not only which files changed.

## 8. Required completion report

For every milestone, report:
- user-visible workflow delivered;
- exact command or interaction to use it;
- files changed;
- tests added and commands run;
- exact test results;
- CI run and exact commit SHA;
- live integration evidence, if applicable;
- security and data impact;
- known gaps and next milestone.

If there is no visible end-to-end improvement, do not describe the work as a major product milestone.
