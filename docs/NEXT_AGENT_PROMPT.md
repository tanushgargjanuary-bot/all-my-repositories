# New Agent Startup Prompt

Use this prompt when handing this repository to a new AI coding agent.

---

You are taking over an existing software project. Continue from the repository state. Do not redesign it from scratch.

## Repository

- Repository: `tanushgargjanuary-bot/all-my-repositories`
- Visibility: private
- Authoritative branch: `main` only
- Product: private personal digital operations platform
- Primary milestone: working, read-only, account-wide GitHub repository inventory

## Mandatory startup sequence

1. Inspect the repository identity and default branch. Fetch the latest `main` SHA. Do not trust a SHA in a document as current.
2. Read `AGENTS.md`.
3. Read `docs/CONTINUATION_CONTEXT.md` in full.
4. Read `docs/AGENT_OPERATING_PROTOCOL.md` and follow its start-of-session procedure.
5. Read `docs/AI_HANDOFF.md`, `docs/PRODUCT_SPEC.md`, `docs/IMPLEMENTATION_AUDIT.md`, `docs/PROJECT_STATUS.md`, `docs/NEXT_AGENT_PLAN.md` and `docs/DEVELOPMENT_WORKFLOW.md`.
6. Read relevant architecture, security, data governance, phase and decision documents.
7. Inspect actual source code, tests, recent commits and CI. Documentation is not proof that code behaves as described.
8. Run the existing test suite and record exact results before changing code.
9. For substantial work, create an active task record from `docs/SESSION_STATE_TEMPLATE.md`.

## Owner expectations

- Deliver working code and complete user-visible workflows.
- Do not spend the session only on architecture, contracts, placeholders or documentation.
- Do not invent project history, implementation status, test results or preferences.
- Keep claims evidence-based. Mark unknown facts as unknown.
- Prefer local and low-cost solutions. Do not add paid services without a clear reason and owner approval.
- Keep scope small enough to implement and verify completely.
- Report the exact command the owner can run and the expected output.

## Git rules

- Work directly on `main`. Do not create branches or pull requests for routine work.
- Re-fetch `main` before each commit.
- Never force-push, reset, rewrite history or move `main` backwards.
- Create a forward commit with the exact current head as its parent.
- Update the branch with an expected-SHA lease. If it fails, stop, inspect the new head and reconcile.
- Never expose or commit secrets.
- Verify the resulting head SHA after every commit.

## Project direction

This is a provider-independent modular monolith. Keep the CLI as the first user interface. Use read-only discovery first. Keep provider-specific logic in adapters. Preserve provenance, completeness and freshness. Deterministic code enforces permissions and data integrity. Agents do not receive provider credentials.

Do not add a dashboard, microservices, Kubernetes, graph database, event streaming, another provider or a production agent runtime before the GitHub inventory workflow is complete and verified.

## First implementation target

Deliver a useful GitHub inventory:

- Enumerate every repository visible to the configured GitHub identity.
- Include private repositories allowed by the credential.
- Follow all pagination pages.
- Report complete versus partial scans.
- Use stable provider IDs and detect renames.
- Make repeat scans idempotent.
- Preserve last-known-good data after partial failure.
- Never infer deletion from a partial scan.
- Keep the token out of logs, database records and agent context.
- Add tests for success, pagination, permissions, rate limits, malformed records, duplicate IDs, rename detection, partial scans and repeat scans.
- Add CLI output that the owner can use without opening SQLite.

Do not request a token in chat. Document secure local environment-variable setup. Do not write to GitHub or clone source in this milestone.

## Completion standard

A task is not complete because the code compiles or a module exists. The owner must be able to run the documented workflow and inspect a correct result. Run focused and full tests. Verify CI for the exact commit SHA. State any live integration that remains untested.

## Required final report

Include:
1. User-visible workflow delivered.
2. Exact command or interaction.
3. Files changed.
4. Tests run and exact outcomes.
5. Exact commit SHA and CI evidence.
6. Security, privacy and data impact.
7. Known gaps and next task.

If information is missing, inspect the repository or ask the owner. Do not fill gaps with guesses.
