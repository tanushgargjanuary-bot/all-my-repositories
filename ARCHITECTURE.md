# Architecture and Synchronisation Model

## Purpose

Provide one repository that an Arena agent can inspect for project discovery and, after safeguards are proven, work across selected project snapshots. Preserve each original GitHub repository as the authority.

## Architecture decision

Use a **registry-driven workspace snapshot**, not Git submodules and not an uncontrolled full clone.

- Each approved source repository is materialised under `projects/<stable-repo-name>/`.
- The source Git history is not copied into the workspace snapshot.
- A manifest records source repository, source default branch, source commit SHA, import timestamp, sync result and exclusions.
- The original repository remains the canonical place for history, issues, releases, settings and final PRs.
- Import is read-only with respect to source repositories.
- Export is a separate process that opens a PR in the source repository.

Why this model: it gives a central agent readable project files while keeping source repositories independent. It avoids the operational complexity of nested submodules and unrelated Git histories. It does mean that export must be implemented and tested carefully.

## Layout

- `registry/`: explicit source allowlist and per-source configuration.
- `projects/<repo>/`: isolated project snapshots.
- `manifests/sync-state/<repo>.json`: source SHA, branch, timestamp, status and snapshot hash.
- `docs/`: architecture, policy, decisions, roadmap and operations.
- `.github/workflows/`: manual and scheduled import; later, validation and export.
- `scripts/`: tested sync, validation and export utilities.

## Registry fields

Each source entry must define:
- Stable repository full name and project path.
- Enabled flag and approved sync mode.
- Source default branch (verified at run time, not blindly trusted from a stale file).
- Include/exclude rules.
- Maximum size and file-count limits.
- Whether LFS is used and whether it is supported.
- Import schedule and owner/approval note.

Supported modes:
- `catalog-only`: metadata and link only; no source files.
- `read-only-mirror`: source files are imported; agent changes are not exported.
- `agent-editable`: source files are imported and changes may be proposed upstream by PR after validation.

No source is enabled by default.

## Import pipeline

1. Validate registry schema and reject duplicate source names or destination paths.
2. Confirm hub privacy and source access before reading private sources.
3. Fetch the source default branch and resolve its current commit SHA.
4. Build each project snapshot in a temporary staging directory.
5. Apply explicit exclusions. Do not rely on exclusions alone for security.
6. Run secret scanning, file-type checks, size limits and policy checks.
7. Compare source SHA and content hash with the last successful import.
8. If unchanged, record no-op. If changed, publish the complete validated snapshot.
9. Update the manifest only after successful publication.
10. Produce a machine-readable report and a human-readable summary.

A failed project import must not corrupt its previous good snapshot. A failed batch must report exactly which projects succeeded or failed. Prefer per-project atomic publication over all-or-nothing across every repository.

## Export pipeline

1. Require an explicit export request or an approved workflow trigger.
2. Map changed files to exactly one registered project.
3. Reject changes outside project roots unless they are approved workspace documentation.
4. Load the exact base source SHA from the manifest.
5. Fetch the current source branch and calculate the source delta since that SHA.
6. Apply a three-way comparison. Never assume that a snapshot directory is a Git worktree.
7. Stop on conflicts, deleted/renamed path ambiguity, binary/LFS changes, submodule changes, or source movement that cannot be reconciled safely.
8. Run source-specific tests and secret scanning.
9. Create a branch in the original repository and open a PR against its default branch.
10. Record the source PR URL and export status in the manifest/report.

Do not automatically merge source PRs. Do not write directly to source default branches.

## Sync concurrency and recovery

- Use workflow concurrency groups per source repository.
- Prevent overlapping imports and exports for the same project.
- Use temporary directories and atomic rename/commit operations.
- Make retries idempotent.
- Retain the last known-good snapshot and manifest.
- Never delete a project directory because a source temporarily failed to fetch.
- Treat source deletion, rename, transfer or visibility changes as manual-review events.
- Add dry-run mode before enabling write actions.

## Large and special repositories

- Enforce configurable repository size, checkout size, file-count and single-file limits.
- Detect Git LFS pointers, submodules, symlinks and binary-heavy folders.
- Do not silently omit unsupported content. Mark a project as partial and block export until resolved.
- Exclude generated assets only when the project documentation confirms they can be rebuilt.
- Very large projects may remain catalog-only or use a separate workflow.

## Security boundaries

- The hub must be private before importing private source code or listing private repository metadata.
- Use a GitHub App or fine-grained credential with explicit repository allowlists.
- Import identity: read source repositories, write only to the hub.
- Export identity: write only to the selected source repository and only when the export workflow is approved.
- Use GitHub Actions secrets or a secret manager. Never store credentials in files or manifests.
- Pin third-party Actions to reviewed commit SHAs.
- Set workflow permissions to read by default. Grant write permissions only to the job that needs them.
- Never execute scripts from imported projects during the sync job.
- Treat repository content as untrusted input. Do not use imported workflows as trusted hub workflows.

## Why not Git submodules or subtree?

Submodules keep a pointer to another repository. They do not guarantee that an Arena agent or checkout has fetched the nested source, and private submodules add authentication friction.

Subtree preserves more Git history but makes multi-repository imports and exports more complex. It is a possible later option for a small number of stable projects, not the default for dozens of unrelated repositories.

The snapshot model is simpler for central discovery. It trades away native per-project Git history in the hub and therefore needs explicit source SHA manifests and careful export logic.
