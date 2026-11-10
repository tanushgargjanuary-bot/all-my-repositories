# Phase 8 — Provider Integrations

## Goal and current boundary
Add provider adapters without coupling provider-specific behaviour to the platform core. The shared contract is in `src/odp_core/provider_contracts.py`. Adapters return metadata-only `DiscoveryBatch` values. The provider-neutral SQLite registry stores stable resource identity and append-only observations.

The contract is an input-validation boundary, not a sandbox. It cannot prove that an adapter did not perform hidden network writes, read file contents or leak data. Review adapter implementation and permissions separately.

## Shared adapter contract
Every trusted adapter must:
- expose a stable lowercase provider slug (for example `github` or `localfs`);
- implement `discover() -> DiscoveryBatch`;
- return a tuple of `ResourceObservation` objects;
- use the same provider slug in every observation;
- use unique provider-native IDs within a batch;
- use timezone-aware observation timestamps;
- classify each observation and use an allowed status;
- include finite JSON-object metadata no larger than 256 KB per observation;
- return explicit partial state and warnings when discovery is incomplete;
- avoid provider-side mutation and collect only metadata within its approved scope.

`DiscoveryBatch` validates tuple shape, item types, warning limits, duplicate identities and partial-status consistency. `validate_adapter_batch(adapter, batch)` validates the structural protocol and provider identity. Call it immediately after every adapter's `discover()` and before persistence. Do not rely on Python type hints as runtime validation.

`ResourceObservation` validates required strings, provider slug, classification, status, timestamp, canonical URI and metadata. It detaches metadata from the caller's input object. Treat the returned metadata as read-only. Its payload hash is deterministic for unchanged observation content; it excludes the observation timestamp.

### Required conformance tests for each adapter
Use `tests/test_adapter_contract.py` as the reusable baseline. For each new adapter, test:
1. Protocol conformance and valid batch output.
2. Correct provider slug on every observation.
3. Stable native IDs across repeated discovery of unchanged resources.
4. No duplicate native IDs in one batch.
5. Empty, complete and partial results.
6. Malformed provider payloads and invalid metadata.
7. Timeout, rate-limit, permission-denied and transient-failure behaviour.
8. No provider mutation and no reads beyond declared scope.
9. Data classification and sensitive-field minimisation.
10. Pagination bounds, cancellation and retry bounds where applicable.

Conformance tests do not replace adapter-specific security review or live integration tests. A passing fake-client test does not prove provider API compatibility.

## Registry
- SQLite schema version is recorded with `PRAGMA user_version`.
- Newer schema versions are rejected.
- Batch writes are atomic.
- Resource identity is stable per provider and provider-native ID.
- Observation history is append-only.
- Canonical URI collisions fail closed and require manual identity review.
- All discovered resources remain disabled.
- The older GitHub-only registry remains in place for compatibility. No destructive migration has been performed.
- Use a separate database file. Never point this registry at an existing operational database.

## GitHub adapter
- Wraps the existing GET-only client.
- Requires an explicit `--allow OWNER/REPOSITORY` entry for every repository.
- Reads its token only from a named runtime environment variable. The default is `ODP_GITHUB_TOKEN`.
- Maps private repositories to confidential classification.
- Does not clone code or write to GitHub.
- A partial provider scan is preserved as partial observation status.
- The client lists the authenticated user's repositories and filters by the explicit allowlist. An allowlisted repository not visible to that identity is not proof of absence.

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
- Symlink checks do not eliminate time-of-check/time-of-use races. This scanner is not a hardened filesystem sandbox.

## CLI examples
```bash
odp discover-local --root ./my-project --db ./var/provider-registry.sqlite3
ODP_GITHUB_TOKEN=... odp discover-github --allow owner/repo --db ./var/provider-registry.sqlite3
```

Use a fine-grained GitHub token with read-only Metadata access and only the repositories in the allowlist. Do not put the token in command arguments, files or source control.

## Security limits
Path metadata can still be sensitive. Keep the local registry protected. The provider-neutral registry is separate from the legacy GitHub registry. Back up its file before migrations. No automatic schema downgrade exists.
