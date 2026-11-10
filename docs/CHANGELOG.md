# Changelog

## Unreleased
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
