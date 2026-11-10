# Operating Rules

## Repository hygiene
- Keep one isolated directory per source repository.
- Keep workspace docs separate from project code.
- Do not flatten projects or move files between projects without explicit scope.
- Exclude caches, build outputs, virtual environments, IDE state, local databases and secrets.
- Do not store a second copy of source documentation in the workspace root.

## Security
- Keep the hub private before adding private source code or private repository metadata.
- Use a GitHub App or fine-grained token scoped to an explicit allowlist.
- Import permissions: source read, hub write.
- Export permissions: selected source write, only in the export job.
- Use GitHub Actions secrets. Never commit credentials.
- Pin Actions to immutable commit SHAs and set minimal workflow permissions.
- Do not execute untrusted project code during import.
- Scan imports and agent diffs for secrets. A scanner is not a guarantee that every secret is found.

## Reliability
- Record source SHA, source branch, timestamp, content hash and result.
- Make imports idempotent and use per-project atomic updates.
- Keep the last known-good snapshot on failure.
- Prevent overlapping syncs for the same project.
- Stop on source rename, transfer, deletion, visibility changes or unsupported repository features.
- Do not silently mark partial imports as successful.

## Change management
- Export only by explicit request or approved workflow.
- Create source branches and PRs. Never push to source default branches.
- Require source-specific tests and review.
- Never auto-merge.
- Keep logs free of secrets and avoid dumping full environment variables.
