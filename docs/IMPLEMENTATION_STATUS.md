# Implementation Status

## Phase 1 — Technical foundation
- Python 3.11+ package, validated configuration, typed models and deterministic deny-by-default policy core.
- Unit tests and minimal read-only CI.

## Phase 1.5 — Durable security
- SQLite grants and approvals.
- Canonical request digest and HMAC approval verification.
- Atomic single-use approval consumption.
- Hash-chained audit ledger with integrity verification.
- Restart, concurrency, expiry, tampering and mismatch tests.

## Phase 2 — Read-only resource discovery
- GET-only GitHub repository metadata client.
- Optional `--allow` allowlist; without it the scan is bounded by what the credential can
  already see. Partial results are labelled partial and never treated as an inventory.
- Pagination host validation, bounded page count and rate-limit partial-result reporting.
- CLI refresh workflow using a separate provider-neutral registry.
- Legacy GitHub-specific SQLite resource registry retained for compatibility.
- Private resources classified as confidential.
- Resources enter the security store only through `odp sync-security`, which registers
  them *inactive*; activation is an explicit operator decision and registration is not
  authorisation.
- No source code import, mirroring or external write operation.

## Phase 8 — Provider integrations (initial)
- Shared runtime-checkable provider-neutral discovery protocol.
- Validated observations and batches with provider matching, unique native IDs, finite bounded JSON metadata, classification, timestamps and partial-state consistency.
- Runtime adapter-boundary validation through `validate_adapter_batch`.
- Reusable conformance tests for GitHub and local filesystem adapters.
- Versioned SQLite provider registry with stable provider-native identity and append-only observations.
- Atomic batch persistence and schema-version checks.
- Explicit CLI requires local roots and GitHub repository allowlists.
- GitHub token is read from a runtime environment variable.
- Local scans skip symbolic links, collect metadata only and report partial results.
- All discovered resources remain disabled.
- The provider-neutral registry is separate from the legacy GitHub registry. No destructive migration has been performed.

## Phase 3 — Project intelligence and knowledge
- Deterministic profiles from registry snapshots.
- Explicit verified, observed, inferred, unknown and outdated claim states.
- Evidence references and SQLite knowledge entries.
- Typed project relationships.
- No source-code scanning, LLM analysis, automatic refresh or provider writes.

## Phase 4 — Agent registry and task management
- SQLite agent registry with provider, capabilities, action/resource allowlists and limits.
- Owner-authenticated registration and task creation through an injected identity provider.
- Task contracts, lifecycle, deadlines, budgets and optimistic version checks.
- Task grants bind the assigned agent to exact resources and actions.
- Owner-controlled cancellation.

## Phase 5 — Controlled execution foundations
- Explicit adapter registration; agents do not select arbitrary adapters.
- Durable policy and approval checks before action execution.
- Source revision precondition and idempotency-key enforcement.
- Single-host resource locks.
- Adapter-defined independent result verification.
- Execution outcomes recorded in the audit ledger.
- No production provider write adapter or credential integration.

## Phase 6 — Operations and recovery
- Read-only SQLite health checks.
- Consistent online backups with versioned manifests, SHA-256 checksums and integrity checks.
- Backup verification and non-destructive restore into a new directory.
- Read-only cross-store consistency checks and explicit operator-verified resolution for reconciliation-required actions are implemented. Remote backup, retention policy/deletion and alert delivery remain future work.

## Phase 7 — Interfaces and automation
- Local CLI for health, backup, backup verification and restore.
- JSON output and stable exit codes.
- Versioned API, scheduler, background worker and dashboard deferred until concrete client and recovery requirements exist.

## Critical limitations
- Host authentication and approval-key lifecycle remain external responsibilities.
- Adapter deadlines and cancellation are cooperative, not hard process isolation.
- SQLite supports one host, not distributed coordination.
- Interrupted external actions still require manual reconciliation. Never retry blindly.
- Agent/task and security state are separate SQLite stores.
- No production sandbox, provider write adapter, secret manager or production deployment exists.
- CLI access is controlled by the local operating system, not by platform authentication.

See `docs/AI_HANDOFF.md` for continuation instructions and the ordered next steps.
