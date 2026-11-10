# Implementation Roadmap

The roadmap is gated. Do not skip a gate because a workflow appears to work once.

## Phase 0 — Correct and secure the foundation
- [x] Inspect the hub and confirm the default branch.
- [x] Discover the repositories visible to the connected GitHub account.
- [x] Draft the registry and workspace rules.
- [ ] Repair and verify the foundation PR so README.md and AGENTS.md remain present.
- [ ] Make the hub private before adding private repository names or source code.
- [ ] Refresh the inventory from GitHub and classify every repository.
- [ ] Approve the initial allowlist and sync mode for each selected source.
- **Exit gate:** private hub, accurate registry, no accidental source enablement, reviewed architecture.

## Phase 1 — Read-only pilot
- [ ] Choose 2–3 small, low-risk public repositories with clear ownership and no special Git features.
- [ ] Build a manual-only import workflow.
- [ ] Validate registry schema, destination uniqueness and default branches.
- [ ] Stage imports, enforce exclusions and scan for secrets.
- [ ] Record source SHA, timestamp, status and content hash.
- [ ] Add dry-run and no-op detection.
- [ ] Test new files, edits, deletions, renames, empty repositories, fetch failures and retry behaviour.
- [ ] Verify source repositories are never modified.
- **Exit gate:** repeatable import, no partial corruption, all test cases pass, source remains untouched.

## Phase 2 — Expand read-only workspace
- [ ] Classify all repositories: active, legacy, duplicate, experimental, archived, empty, large or excluded.
- [ ] Enable approved projects in small batches.
- [ ] Add per-project README/agent notes only where they add useful context.
- [ ] Add size, file-count, LFS, submodule and binary checks.
- [ ] Add sync health report and stale-snapshot warnings.
- **Exit gate:** every mirrored project has a valid manifest and visible sync status.

## Phase 3 — Arena usability
- [ ] Test what Arena actually checks out and whether it can read all project directories.
- [ ] Add routing instructions that map a task to one project.
- [ ] Require the agent to inspect project instructions and source SHA before edits.
- [ ] Test one task that changes one project and one task that spans projects.
- [ ] Confirm agent changes do not accidentally modify registry, manifests or another project.
- **Exit gate:** Arena can locate, inspect and edit only the intended project with clear provenance.

## Phase 4 — Controlled upstream export
- [ ] Build export as a separate, manually triggered workflow.
- [ ] Use a GitHub App or fine-grained token with access to one approved source at a time.
- [ ] Implement base-SHA verification and three-way conflict checks.
- [ ] Reject ambiguous deletes/renames, LFS/submodule/binary cases until explicitly supported.
- [ ] Run project tests and secret scanning.
- [ ] Create source branch and PR. Do not merge automatically.
- [ ] Test against a disposable repository first.
- **Exit gate:** source PR content matches the intended diff and no source default branch is modified.

## Phase 5 — Operational automation
- [ ] Add scheduled imports only after manual imports are stable.
- [ ] Add per-project concurrency locks and retry limits.
- [ ] Add failure alerts and a sync dashboard.
- [ ] Document onboarding, pausing, removal and recovery.
- [ ] Review credential scope and rotate credentials.
- **Exit gate:** routine failures are visible, recoverable and do not damage source repositories.

## Explicit non-goals for the first release
- No automatic merge to source repositories.
- No automatic inclusion of every account repository.
- No mirroring of Git history.
- No guaranteed support for LFS, submodules, very large files or binary-heavy projects.
- No execution of imported project workflows.
