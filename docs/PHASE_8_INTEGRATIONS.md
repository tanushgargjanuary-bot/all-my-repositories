# Phase 8 — Provider Integrations

## Goal
Add provider adapters without coupling provider-specific behaviour to the platform core. Start with read-only local filesystem discovery. Add other providers only after the adapter contract and security tests are stable.

## Local filesystem adapter — initial boundary
- The operator must supply each scan root explicitly.
- The root must exist and be a directory. A symbolic-link root is rejected.
- Nested symbolic links are skipped. The scanner does not follow them.
- The scanner returns relative paths and basic metadata only: entry type, file size and modification time.
- It does not read file contents, inspect secrets, execute files, follow links, or write to the scanned filesystem.
- Depth and entry-count limits bound work. Reaching a limit marks the result partial.
- Permission errors and entries that change during scanning produce warnings. A partial result must never be represented as a complete inventory.
- The initial adapter does not persist results to the resource registry. The current registry schema is GitHub-specific. A provider-neutral schema and migration are separate work.

## Security notes
A local scan can expose sensitive path names and metadata. Keep output local and protect logs. Do not scan home directories, system roots, mounted volumes or shared locations unless the operator has a clear need and explicitly selects them. Run with the least filesystem permissions needed.

Symbolic-link checks reduce traversal risk but cannot eliminate time-of-check/time-of-use races on a concurrently modified filesystem. This implementation is metadata discovery, not a hardened filesystem sandbox. Do not use it as an authorization boundary.

## Exit criteria
- Stable provider-neutral resource and observation contract.
- Explicit root allowlist and bounded traversal.
- Symlink, path-boundary, permission, race and resource-limit tests.
- Partial-result semantics are visible to callers.
- Provider-specific persistence is added only after a reviewed schema migration.
- No external writes or agent access to local filesystem credentials.
