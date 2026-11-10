# Changelog

## Unreleased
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

## Phase 4 and 5
- Added agent registry, task contracts, controlled execution foundations and durable audit integration.

## Phase 3
- Added evidence-backed project profiles and structured knowledge.

## Phase 2
- Added read-only GitHub metadata discovery and resource registry.

## Phase 1 and 1.5
- Added deterministic policy foundations and durable SQLite security state.
