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

## Current implementation limits at 2026-12-01 audit

- Local Python application code and SQLite stores exist. This is not a blank repository.
- Deterministic policy, durable security/approval foundations, discovery adapters, project intelligence foundations, agent/task orchestration foundations and local operations code exist.
- GitHub discovery is read-only. It scans every repository visible to the configured
  credential, or an explicit `--allow` subset when one is supplied. Completeness is
  recorded per scan; a partial scan is labelled partial and never treated as a full
  inventory.
- The last live scan is recorded in `PROJECT_STATUS.md`. An inventory is a point-in-time
  observation and is never refreshed automatically.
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
- Discovered resources are registered *inactive* in the security store by
  `odp sync-security`; an inactive resource denies every task until an owner activates it
  (`--activate`). This is a deliberate default, not a missing feature.
- Approval exemptions are code-defined. A grant can opt in to a safe read action, but
  never to `merge`, `deploy_production`, `delete_resource`, `change_permissions` or
  `change_security_settings` (`docs/decisions/0007-*`).
- Adapter retries are bounded (three attempts, 1s/2s/4s) and refuse redirects, so a
  provider-side redirect cannot carry the token to another host.
- The provider-neutral registry remains separate from the legacy
  `resource_registry.py`, which is retained for its tests only. No destructive migration
  has occurred; new work uses `ProviderRegistry`.
- The in-memory `PolicyEngine` is the reference implementation of the rules, not a
  runtime path: the durable `SecureAuthorizer` is what the execution service calls. Both
  now read the same `models.AUTOMATIC_ACTIONS` constant.

## Evidence rule

A module existing is not proof that its workflow works. A passing unit test is not proof of live provider compatibility. A partial scan is not a complete inventory. An inferred claim is not a verified fact.

For the detailed module and workflow audit, see [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md). For the next implementation priorities, see [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md).

## Decision rule

Record what is supported, what is not, what evidence exists and what must happen before enabling a capability. Do not hide limitations behind optimistic wording.
