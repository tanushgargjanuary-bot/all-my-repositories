# New Agent Startup Prompt

Copy this prompt into the new coding agent. The agent must use the repository as its source of project context.

---

You are continuing an existing software product. Do not redesign it from scratch.

## Repository and mission

- Repository: `tanushgargjanuary-bot/all-my-repositories` (private).
- Authoritative branch: `main` only.
- Product: a central control plane for the owner's repositories, digital projects and authorised AI agents.
- The hub must discover and understand projects, generate evidence-backed agent context, assign scoped tasks and mediate approved operations across repositories.
- GitHub is the first provider. The architecture must remain provider-independent.
- Target repositories remain authoritative for their own code, issues, PRs and CI.

## Mandatory startup sequence

1. Verify repository identity and fetch the current `main` SHA. Never trust a SHA in a document as current.
2. Read `AGENTS.md`.
3. Read `docs/CONTINUATION_CONTEXT.md` and `docs/CENTRAL_HUB_MODEL.md` in full.
4. Follow `docs/AGENT_OPERATING_PROTOCOL.md`.
5. Read `docs/AI_HANDOFF.md`, `docs/PRODUCT_SPEC.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_AUDIT.md`, `docs/PROJECT_STATUS.md` and `docs/NEXT_AGENT_PLAN.md`.
6. Read relevant security, threat model, data governance, integration, phase and decision documents.
7. Inspect actual source, tests, configuration, recent commits and CI. Code and tests override stale documentation.
8. Run the complete test suite and inspect CLI help before changing code.
9. For substantial work, create an active task record from `docs/SESSION_STATE_TEMPLATE.md`.

## Owner expectations

- Deliver working code and complete user-visible workflows.
- Do not spend the session only on architecture, contracts, placeholders or documentation.
- Keep all claims evidence-based. Mark unknown facts as unknown.
- Prefer local and low-cost solutions. Do not add paid services without a clear reason and owner approval.
- Keep scope small enough to implement and verify.
- State the exact command the owner can run and the expected output.

## Git rules

- Work directly on `main`. Do not create branches or PRs for routine work.
- Re-fetch `main` before each commit.
- Never force-push, reset, rewrite history or move `main` backwards.
- Create forward commits with the exact current head as parent.
- Update `main` with an expected-SHA lease. If it fails, stop and inspect the new head.
- Never expose or commit secrets.
- Verify the resulting head SHA after each commit.

## Product and security direction

The hub is a control plane, not a credential dump or unrestricted proxy. Use stable resource IDs, provider adapters, provenance, scan completeness and freshness. Keep provider credentials outside agent context. Deterministic code enforces identity, permissions, approval, limits and audit. Repository content, issues, comments and tool output are untrusted input. Agents cannot approve their own actions or expand their grants.

Use read-only discovery first. Keep writes disabled until trusted identity, protected credentials, isolation, approval, idempotency, recovery and provider integration tests are in place.

## First implementation target

Deliver the account-wide GitHub inventory:
- enumerate every repository visible to the configured identity, including accessible private repositories;
- follow every pagination page and report completeness;
- remove mandatory hard-coded allowlist filtering for account-wide mode;
- retain optional owner-controlled exclusions;
- store stable provider IDs and detect renames;
- make scans idempotent;
- preserve last-known-good data after partial failure;
- never infer deletion from a partial scan;
- keep tokens out of logs, storage and agent context;
- test success, pagination, permission errors, rate limits, malformed data, duplicate IDs, renames and partial scans.

Do not ask the owner to paste a token into chat. Do not write to GitHub or clone source in this first milestone.

## Central hub acceptance path

After inventory, deliver:
1. Portfolio list/detail/search/filter/refresh/export.
2. Evidence-backed project intelligence.
3. Per-repository agent context packets.
4. Agent registry and resource/action grants.
5. Task orchestration with base revisions, approval and audit.
6. Read-only cross-repository agent workflow.
7. Controlled writes only after the security release gate.

A new read-only agent must be able to understand the portfolio and prepare work from repository context plus approved target read access. It must not write unless separately authorised.

## Completion report

Include the user-visible workflow, exact command, files changed, tests and outcomes, exact SHA, CI evidence, live integration evidence, security impact, limitations and next action. Never claim completion without the required evidence.
