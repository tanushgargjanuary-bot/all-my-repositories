# Phase 8 — Provider Integrations

## Goal
Add provider adapters without coupling provider-specific behaviour to the platform core. The shared contract is in `provider_contracts.py`. Adapters return metadata-only `DiscoveryBatch` values. The provider-neutral SQLite registry stores stable resource identity and append-only observations.

## Shared contract
Each observation contains provider ID, provider-native resource ID, resource type, display name, data classification, source URI, observation time, status and JSON metadata. Canonical URIs are optional because local resources do not have public URLs. Observations have a deterministic SHA-256 payload hash.

The registry uses SQLite `PRAGMA user_version` for schema versioning. It rejects databases created by a newer schema. Batch writes are atomic. All discovered resources remain disabled. The older GitHub-only registry remains in place for compatibility; no destructive migration has been performed.

## GitHub adapter
- Wraps the existing GET-only client.
- Requires an explicit `--allow OWNER/REPOSITORY` entry for every repository.
- Reads its token only from a named runtime environment variable. The default is `ODP_GITHUB_TOKEN`.
- Maps private repositories to confidential classification.
- Does not clone code or write to GitHub.
- A partial provider scan is preserved as partial observation status.

## Local filesystem adapter
- The operator must supply each scan root explicitly with `--root`.
- The provider registry database must be outside the selected root.
- The root must exist and be a directory. A symbolic-link root is rejected.
- Nested symbolic links are skipped. The scanner does not follow links by design.
- The scanner returns relative paths and basic metadata only: entry type, file size and modification time.
- It does not read file contents, execute files or write to the scanned filesystem.
- Depth and entry-count limits bound results. A scan is partial only when it cannot inspect all entries within those limits or an access error occurs.
- Local resource IDs use a hash of the selected root plus the relative path. The raw absolute root is not copied into observation URIs.
- Local observations default to confidential classification.
- A partial scan exits with status 3. A failed scan exits with status 2.

## CLI examples
```bash
odp discover-local --root ./my-project --db ./var/provider-registry.sqlite3
ODP_GITHUB_TOKEN=... odp discover-github --allow owner/repo --db ./var/provider-registry.sqlite3
```

Use a fine-grained GitHub token with read-only Metadata access and only the repositories in the allowlist. Do not put the token in command arguments, files or source control.

## Security limits
Path metadata can still be sensitive. Keep the local registry protected. Symbolic-link checks reduce traversal risk but do not eliminate all time-of-check/time-of-use races on a concurrently modified filesystem. This is not a hardened filesystem sandbox or an authorization boundary.

The provider-neutral registry is a separate schema and database from the legacy GitHub registry. Do not point it at an existing operational database. Back up its file before migrations. No automatic schema downgrade exists.
