# Limitations, Risks and Mitigations

This document describes current technical boundaries. It is not a statement that every risk is solved.

## General risks

1. Scope can consume more time than it saves. Require a real use case, owner and success measure before adding a subsystem.
2. Every module and integration adds maintenance and security exposure. Track usage, reliability, cost and maintenance; retire low-value features.
3. Provider APIs differ in permissions, rate limits and supported operations. Expose adapter limits; do not promise uniform behaviour.
4. Cached observations and summaries become stale. Use timestamps, freshness policies and visible outdated states.
5. Agents can misunderstand, duplicate work or report false success. Use structured tasks, isolation and independent verification.
6. External content can inject malicious instructions. Treat it as untrusted data and enforce policy outside the LLM.
7. Connected accounts may have broad access. Use separate identities, short-lived credentials and resource/action scopes.
8. Data copies can drift or expose sensitive information. Define one authority per data type and minimise copies.
9. Providers can fail or change APIs. Use adapter isolation, contract tests, health checks and graceful degradation.
10. Concurrent actors can conflict. Use locks, optimistic concurrency and stale-state checks.
11. Backups may be incomplete or unusable. Test restoration and document recovery objectives.
12. AI, API and storage costs can grow. Use budgets, quotas, usage records and alerts.

## Technical limits

- GitHub access does not imply access to other providers or local files.
- ChatGPT's connected GitHub integration does not pass credentials into this application.
- The application requires its own runtime credential for GitHub API access.
- A registry does not fetch source code. It stores data supplied by a discovery process.
- GitHub Actions credentials do not automatically grant cross-repository access.
- Scanners cannot guarantee detection of all secrets or vulnerabilities.
- Sandboxes reduce risk but do not eliminate it.
- Provider APIs may not expose all settings or historical data.
- A modular monolith still needs strict boundaries and tests.

## Current implementation limits at 2026-11-11 audit

- Local Python application code and SQLite stores exist. This is not a blank repository.
- Deterministic policy, durable security/approval foundations, discovery adapters, project intelligence foundations, agent/task orchestration foundations and local operations code exist.
- GitHub discovery is read-only and currently filters repositories through an explicit allowlist. It is not yet a usable full-account inventory workflow.
- No live complete GitHub inventory scan is recorded.
- The provider-neutral registry stores observations; it does not discover resources by itself.
- Project profiles do not automatically inspect source trees, dependencies, tests, CI or security posture.
- No production identity provider or session management exists.
- HMAC key storage and rotation remain external responsibilities.
- The audit hash chain is not immutable against a privileged database administrator.
- SQLite supports a single host, not distributed coordination.
- Adapter deadlines and cancellation are cooperative, not hard process isolation.
- No production sandbox, production provider write adapter, secret manager or production deployment exists.
- No external AI agent runtime is established as a complete delegated workflow.
- No network API, dashboard, scheduler, background worker, remote backup or alert delivery exists.
- All discovered resources remain disabled.
- The provider-neutral registry remains separate from the legacy GitHub registry. No destructive migration has occurred.

## Evidence rule

A module existing is not proof that its workflow works. A passing unit test is not proof of live provider compatibility. A partial scan is not a complete inventory. An inferred claim is not a verified fact.

For the detailed module and workflow audit, see [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md). For the next implementation priorities, see [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md).

## Decision rule

Record what is supported, what is not, what evidence exists and what must happen before enabling a capability. Do not hide limitations behind optimistic wording.


## Portfolio workflow limits after 2026-11-11

- Source inspection is bounded and read-only. It is not a complete code audit, dependency resolver or vulnerability scanner.
- Source inspection needs Contents read permission. No live scan has been performed by the app.
- Scan history and rename observations exist, but discover-github does not yet populate the ledger.
- Grant and proposal APIs require trusted host authentication. Do not expose the low-level store to agents.
- Workflow task records are not unified with orchestration.TaskManager.
- Local proposal workspaces do not execute code and are not a hardened sandbox. Symlink checks do not eliminate filesystem race conditions.
- Proposal apply requires a provider adapter with provider-side compare-and-swap. No production GitHub write adapter exists.
- The audit chain is not immutable against privileged database access. Storage is single-host SQLite.
- New APIs are not yet exposed through CLI or network service.

## Operational hardening batch after 2026-12-05

- Task transitions are now validated against one declared state graph. Terminal
  tasks cannot be revived through the store; caller-declared `allowed` sets can
  only narrow the graph, never widen it.
- Adapter execution is bounded by `run_with_deadline`. This frees the *calling*
  thread at the deadline. It cannot kill a hung worker thread, so adapters must
  still set their own socket timeouts. This is cooperative timeout, not process
  isolation or a sandbox.
- `fleet_ops` lease timestamps are stored and compared in UTC. Earlier builds
  compared caller-local ISO text, which could free a live lease early.
- Structured JSON diagnostics exist (`odp_core.diagnostics`). They are for
  diagnosis only. They are not a tamper-proof audit ledger and not a metrics or
  tracing backend; the hash-chained security stores remain authoritative.
- The commit gate (`tools/check_secrets.py`) catches known token formats and
  private keys only. It is not a secret scanner and does not replace provider
  secret scanning or history rewriting after a leak.
- `ODP_ENV`/`ODP_LOG_LEVEL`/task limits are applied by the CLI. `odp serve`
  requires a non-empty `ODP_SERVER_TOKEN` and warns on stdout when serving
  without auth; it is still a read-only, single-host, local-use server.
- Still absent: hard sandbox, production identity provider, distributed
  coordination, metrics/alerting, and a unified task store across modules.

## Approval delegation after 2026-12-05

- Merge, deploy, permission and security-setting changes can run without a fresh
  per-request approval. This is the owner's decision (ADR 0009), not a bug.
- The replacement controls are: grant-scoped actions and resources, a merge
  allowlist that is empty by default, a required lease, required passing checks,
  and a protected-base-revision guard.
- **Residual risk:** an allowlisted repository with passing checks can be merged
  without a human reading the change. The owner cannot review diffs, so tests
  and the "no checks = reject" rule are now load-bearing.
- Repository deletion always needs human approval and is never automated.
- `.deb` analysis is static reading only. It does not prove a package is safe or
  that it will run; it only reports what the file declares.

