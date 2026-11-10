# Project Status

**Status:** Local implementation foundations exist; complete end-to-end product workflows remain incomplete.  
**Last reviewed:** 2026-11-11  
**Historical implementation audit baseline:** `1488edd31515edb24c31e7ed536dab6c9c5bcd9d`  
**Handoff documentation baseline:** `5bc8e0440bb4535c6e13cdaea8145f8f6204cbe3` (documentation CI passed; no application tests were run for that documentation-only commit)  
**Default branch:** main  
**Repository visibility:** Private

## Summary

This repository contains real Python application code, SQLite persistence, a local CLI and unit tests. It is not just architecture documentation.

However, it is not yet the complete personal digital operations platform. In particular, there is no live account-wide GitHub inventory, automated repository source analysis, dashboard, network API, scheduler, background worker, production agent runtime, production write adapter or hosted deployment.

The previous development sequence over-invested in architecture, contracts and foundations before delivering complete user-visible workflows. Future work must prioritise end-to-end features.

## Implemented local foundations

- Python package, configuration, models, CLI and tests.
- Deterministic local policy core.
- SQLite grants, approvals and hash-chained audit records.
- Read-only GitHub metadata client with explicit repository allowlist.
- Bounded, metadata-only local filesystem discovery.
- Provider-neutral observation and batch contract.
- GitHub and local discovery adapters.
- Versioned provider-neutral SQLite registry with atomic batch persistence.
- Evidence-backed project profiles, knowledge entries and typed relationships.
- Agent registry, task contracts, resource/action scope and controlled execution foundations.
- Local SQLite health checks, consistent backup, checksum verification and non-destructive restore.
- Read-only cross-store consistency inspection and operator-verified interrupted-action resolution.

These are local implementations and foundations. They must not be described as production-ready hosted services.

## Not delivered as complete user workflows

- Account-wide discovery of every repository accessible to the configured GitHub identity.
- A live, complete, populated GitHub inventory.
- Useful inventory list/search/show/refresh interface for the owner.
- Repository source-tree, dependency, architecture, test, CI and security analysis.
- Evidence-backed portfolio health and prioritisation views.
- Cross-project search interface.
- End-to-end delegation to external AI agents.
- Production-safe development orchestration with a sandbox.
- Network API, dashboard, scheduler, background worker, monitoring and alert delivery.
- Remote backup and disaster recovery.

## Not enabled / security prerequisites

- Production identity provider or session management.
- Protected HMAC key storage and rotation.
- Production secrets manager.
- Agent code sandbox or hard process isolation.
- Any production provider write adapter.
- Multi-host coordination or distributed locks.
- Automated provider-state reconciliation. Operator verification is required; no blind retry is allowed.
- Production deployment or production credentials.

## Critical GitHub clarification

The application does not inherit the GitHub connection available to ChatGPT or another AI agent. It requires its own runtime credential. The current client calls the paginated repository-list endpoint but filters records through an explicit allowlist. No live full-account scan is recorded.

The first priority is to deliver full read-only inventory with pagination, completeness reporting, idempotent repeat scans, rename detection and safe partial-scan behaviour.

## Agent handoff operations

- Canonical context: `CONTINUATION_CONTEXT.md`.
- Copy-ready startup prompt: `NEXT_AGENT_PROMPT.md`.
- Session lifecycle and evidence rules: `AGENT_OPERATING_PROTOCOL.md`.
- Active task record template: `SESSION_STATE_TEMPLATE.md`.
- Chronological history: `WORK_LOG.md`.

These documents improve continuity. They do not transfer credentials, connected-app permissions, local machine state or the exact chat transcript.

## Security boundaries

- A Principal must come only from a trusted host authenticator. Never build it from user-supplied role or actor fields.
- Agent capability declarations do not prove trust.
- The durable authorizer remains the final policy gate.
- Agents never receive provider credentials.
- Adapter timeouts are cooperative. Use process isolation for untrusted or potentially stuck code.
- A provider may complete an action even if the client times out. Reconcile before retry.
- SQLite stores are single-host. Protect database files and backups with OS permissions and encrypted storage.
- CLI commands run with local OS permissions. Do not expose the CLI as a network service.
- Restore creates a new directory and does not replace live databases.
- All discovered resources remain disabled.

## Next work

Follow [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md). Deliver GitHub inventory first. Do not begin a dashboard, another provider adapter or an agent runtime before the inventory workflow works end-to-end.

**Documentation is not enforcement. A design is not an implementation. A module is not a finished workflow.**
