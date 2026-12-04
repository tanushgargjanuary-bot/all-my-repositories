# Active Task Record

## Identity
- **Task ID:** sqlite-schema-versioning
- **Title:** Add forward-compatible schema version guards to security and orchestration stores
- **Status:** In progress
- **Started:** 2026-12-04
- **Authoritative branch:** main

## Outcome
Bring SecurityStore and OrchestrationStore in line with the versioned SQLite stores. Preserve existing unversioned databases as schema version 1, reject databases created by a newer application, and never reset or discard existing data.

## Scope
- Add explicit schema version constants and PRAGMA user_version checks.
- Preserve compatibility with existing version-0 databases using the current schema.
- Reject future schema versions before running DDL.
- Add persistence, legacy-upgrade and future-version rejection tests.

## Excluded
- Schema changes, data migrations or cross-store task migration.
- Automatic backup/restore or repair.
- Distributed database guarantees.

## Acceptance criteria
- [ ] Both stores record schema version 1.
- [ ] Existing version-0 databases remain readable and are marked version 1.
- [ ] Future schema versions are rejected without modification.
- [ ] Tests and CI pass on the exact final main SHA.

## Verification
Pending.
