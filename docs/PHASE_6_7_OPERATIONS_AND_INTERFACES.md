# Phases 6 and 7 — Operations and Interfaces

## Scope

This delivery adds a local operator surface and verified SQLite backup/restore. It does not add an API server, scheduler, dashboard, background worker, provider writes or production agent runtime. Those features need real authentication, lifecycle and operational requirements first.

## Phase 6: operations and recovery

### Implemented
- Read-only health checks for named SQLite files.
- Consistent snapshots through SQLite's online backup API. This captures committed WAL state.
- Per-database SQLite integrity checks.
- SHA-256 checksums, byte sizes and SQLite user_version in a versioned manifest.
- Backup verification before restore.
- Restore into a new directory. Existing destinations are never overwritten.
- Staging directories and atomic directory rename on the same filesystem.
- Path validation for manifest entries.

### Operator commands
```bash
odp health --db security=var/security.sqlite3 --db resources=var/resources.sqlite3
odp backup --db security=var/security.sqlite3 --db resources=var/resources.sqlite3 --output backups/2026-11-10
odp verify-backup backups/2026-11-10
odp restore backups/2026-11-10 --output recovery/2026-11-10
```

The operator must list every database explicitly. The platform does not guess database paths. Protect backup directories with OS permissions and encrypted storage. Keep backups off-host where required. Test restore before relying on a backup.

### Recovery limits
- This is a file-backed, single-host SQLite workflow. It is not distributed backup orchestration.
- The manifest does not contain source paths or secrets.
- Restore does not replace live databases. An operator must validate the restored files and perform a controlled application cutover.
- No automatic deletion, retention policy or remote backup target is configured.
- A valid SQLite file does not prove cross-store business consistency.
- Interrupted external actions remain reconciliation-required. This release does not release resource locks or retry actions automatically.
- Hash-chain verification and task/security cross-store reconciliation remain separate follow-up work.

## Phase 7: interfaces and automation

### Implemented
- A small Python CLI for health, backup, backup verification and restore.
- Stable exit codes: 0 for success, 2 for an operational or health failure.
- JSON output for scripts and future integrations.
- No network listener, API authentication surface, scheduler or dashboard.

### Deferred by design
A versioned API is not justified until a second client needs it. Scheduling is deferred until workflows have safe cancellation, recovery and alert delivery. A dashboard is deferred until reliable operational data and real user tasks justify its cost.

## Security model
- The CLI runs with the local operator's OS permissions. It is not an authentication boundary.
- Do not expose it as a network service.
- Never pass agent-controlled paths or database names without host-side validation.
- Backups contain sensitive grants, approvals, task metadata and audit records. Treat them as confidential.
- Do not place HMAC keys or provider credentials in the backup directory.
- The restore command refuses an existing destination. It does not perform destructive in-place restore.

## Verification
Run `PYTHONPATH=src python -m unittest discover -s tests -v`.
Run `PYTHONPATH=src python -m odp_core.cli --help` or install the package and use `odp --help`.


## Recovery extension

### Cross-store consistency inspection
The `odp consistency` command checks SQLite integrity and compares resource identities, active task grants, agent references, action states, resource locks, knowledge resource references and relationship endpoints. It is read-only. It reports unresolved actions as unhealthy. It does not guess which store is correct or repair records automatically.

### Interrupted action resolution
An action in `reconciliation_required` retains its resource lock. An operator must independently inspect provider state, then record a verified outcome with the observed provider revision, evidence reference, local operator identity and explicit succeeded or failed outcome.

`odp resolve-action` writes request and completion events to the security audit chain. It writes an operator resolution record, changes the action state and releases the matching lock in one orchestration-store transaction. It refuses running actions, missing locks and duplicate resolutions. It does not contact a provider and does not retry the action.

```bash
odp consistency --security-db var/security.sqlite3 --registry-db var/registry.sqlite3 --orchestration-db var/orchestration.sqlite3 --intelligence-db var/intelligence.sqlite3

odp resolve-action --security-db var/security.sqlite3 --orchestration-db var/orchestration.sqlite3 --action-id action_... --outcome succeeded --observed-revision rev-42 --evidence "provider audit event 1234" --operator-id local-admin
```

The operator identity is a local audit label, not an authenticated identity provider. Restrict CLI access through OS account controls. Cross-database atomic transactions are not claimed. If audit append fails after the orchestration transaction commits, inspect the local resolution record before further action.

## Remaining deliberate deferrals
- Remote backup needs a selected storage provider and credentials. No remote copy is configured.
- Retention deletion needs an approved retention policy and data-classification rules. No automatic deletion is provided.
- Alert delivery needs a configured notification channel. No external alert is sent.
- API, scheduler and dashboard remain deferred. The CLI is the supported local interface. Do not expose it as a network service.
