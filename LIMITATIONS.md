# Known Limitations and Risks

## Product limitations

1. **Arena is repository-scoped.** A central repository only gives Arena access to project files that are actually present in its checkout. A registry of links alone does not expose the source code of every repository.
2. **A snapshot is not a live source repository.** It can become stale between sync runs. Every project needs a visible source SHA and last-sync status.
3. **The hub is not the canonical Git history.** Snapshot imports do not preserve each source repository's commit graph, tags, branches, issues, PRs, releases or settings.
4. **Two-way sync is not automatic.** Agent edits in a snapshot need a dedicated exporter. Safe export requires base-SHA tracking, three-way comparison, conflict handling and source PR creation.
5. **Cross-repository permissions are separate.** Access to the hub does not imply access to all source repositories. Private sources and source PR creation need correctly scoped credentials.
6. **Private content in a public hub is a data leak.** Repository names and metadata can also be sensitive. The hub must be private before private metadata or code is stored.
7. **GitHub Actions is not a magic credential bridge.** The default GITHUB_TOKEN is scoped to its own repository. Cross-repository access needs a GitHub App installation token or a fine-grained PAT with explicit repository access.
8. **Special Git features need explicit support.** Git LFS, submodules, symlinks, large binaries, generated assets and unusual Git layouts can make snapshots incomplete or exports unsafe.
9. **Large inventories create maintenance cost.** Dozens of repositories increase checkout time, Actions usage, storage, scanning time and sync failure surface.
10. **The sync system cannot infer project quality.** A successful file transfer does not mean a project builds, tests pass, dependencies are safe or the README is accurate.

## Current integration limitations

The connected GitHub tools can inspect repositories, read and write Git objects/files, create branches and PRs, and inspect workflow runs. They do not provide a supported action here to:
- Change repository visibility.
- Create or update GitHub Actions secrets.
- Install/configure a GitHub App or grant it repository access.
- Guarantee a full local Git clone with all branches, tags, LFS objects and submodules.
- Run the repository's code or test suites in the user's environment.

The GitHub Actions workflow can be authored in the repository, but credentials and repository settings still need to be configured by an account owner.

## Operational risks and controls

| Risk | Control |
|---|---|
| Private code leaks | Private hub first; private metadata excluded until then |
| Stale mirror | Per-project source SHA and stale status |
| Partial import | Temporary staging and atomic publication |
| Upstream changed | Three-way comparison; stop on conflicts |
| Secret missed by scanner | Exclusions plus scanning plus human review |
| Wrong project modified | Strict path-to-source mapping |
| Token compromise | Least privilege, job-scoped access, rotation |
| LFS/submodule omitted | Detect and block unsupported cases |
| Failed scheduled sync | Keep last known-good snapshot and alert |
| Export creates wrong PR | Disposable-repo test and PR diff verification |

## Important distinction

This architecture improves project discovery and gives Arena one place to inspect approved code. It does not make Arena a fully autonomous multi-repository developer. Original repositories still need to be opened or updated for source-level PRs, reviews, releases, issues and settings.
