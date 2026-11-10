# AI Agent Operating Protocol

This document defines how an AI agent must preserve continuity while working in this repository.

## 1. Source-of-truth order

When information conflicts, use this order:

1. Latest source code, tests and configuration on the verified `main` commit.
2. `AGENTS.md`, security controls and explicit owner instructions.
3. Current product specification and accepted decision records.
4. Current implementation audit, project status and active task record.
5. Continuation context, work log and next-agent plan.
6. Historical commits, old chat transcripts and AI-generated summaries.

A document is not proof that a feature exists. A passing unit test is not proof of live provider integration. A CI result applies only to the SHA it tested.

## 2. Start-of-session protocol

1. Fetch the current `main` head. Record its full SHA and timestamp.
2. Confirm repository identity, default branch and working-tree state.
3. Read `AGENTS.md`, `CONTINUATION_CONTEXT.md`, this protocol and the active task record.
4. Read the product, architecture, security and decision documents that apply.
5. Inspect actual source, tests, configuration and recent commits.
6. Check CI for the current SHA. Record missing, queued, failed and successful checks accurately.
7. Run the existing test suite before changes when the environment permits.
8. Compare implementation with documentation. Record stale or conflicting claims.
9. Select one bounded user-visible outcome. Define acceptance criteria before coding.

Do not re-read every historical log entry when the active task record and current source answer the question. Follow links only when needed.

## 3. Task states

Use one explicit state:

- **Proposed:** discussed, not approved or scheduled.
- **Ready:** scope and acceptance criteria are clear.
- **In progress:** implementation has started.
- **Blocked:** progress needs an external action or decision.
- **Implemented:** code exists, but required verification is incomplete.
- **Verified:** required tests and integration checks passed for a known commit.
- **Live-verified:** the owner-authorised real workflow ran and its output was inspected.
- **Deferred:** intentionally postponed with a reason.
- **Rejected:** considered and not accepted, with a reason.

Do not collapse these states into a vague "done".

## 4. Implementation protocol

For each task:

1. State the user-visible result.
2. Identify affected modules, data stores, interfaces and external systems.
3. Identify security, privacy, compatibility, migration and recovery risks.
4. Inspect existing contracts before adding new ones.
5. Implement the smallest complete workflow. Avoid empty placeholders.
6. Add success, failure, boundary and security tests.
7. Test failure recovery and repeated execution when state changes.
8. Inspect the full diff for unrelated changes, secrets and unsupported claims.
9. Update documentation only after checking behaviour against code and tests.

Do not add an abstraction only because it may be useful later. Show the current requirement and simpler alternatives first.

## 5. Evidence and claim discipline

Use these evidence levels:

| Level | Minimum evidence |
|---|---|
| Designed | Specification or decision exists. |
| Implemented | Relevant code path exists. |
| Unit-tested | Focused automated tests pass. |
| Integration-tested | Components or external boundary tested together. |
| CI-verified | CI completed successfully for the exact commit SHA. |
| Live-verified | Real owner-authorised workflow completed and output inspected. |
| Production-ready | Operational, security, recovery and deployment requirements were reviewed and met. |

Never infer a stronger level from a weaker one. For every important claim, record a source: file and symbol, test name, command output, CI URL, provider response or owner confirmation. If evidence is missing, write **Unknown** or **Not verified**.

## 6. Failure and investigation records

Record useful details when an approach fails:

- Symptom and exact error.
- Environment and commit SHA.
- Reproduction steps.
- Root cause, if confirmed.
- Approaches tried and why they failed.
- Current workaround, if any.
- Remaining uncertainty.
- Evidence that would confirm the fix.

Do not record secrets, raw tokens, private personal data or large unfiltered logs. Redact sensitive values. Do not repeat a failed approach without a new reason or changed condition.

## 7. Decision protocol

When a decision changes architecture, security, data format, provider behaviour or owner workflow:

1. Search existing decision records.
2. State the problem and constraints.
3. Record the selected option and rejected alternatives.
4. Explain trade-offs and migration or compatibility impact.
5. Add a numbered record under `docs/decisions/` when the choice is durable.
6. Update dependent product, architecture and handoff documents.

Do not silently reverse an accepted decision. Ask the owner when the change exceeds the agent's authority.

## 8. Persistent state protocol

Maintain three distinct records:

- **Continuation context:** stable project purpose, current decisions, implementation reality, constraints and next priority.
- **Work log:** chronological milestones, investigations and corrections.
- **Active task record:** exact task, outcome, scope, acceptance criteria, blockers, changed files and verification evidence.

Do not turn the continuation context into a transcript. Keep it concise. Put detailed history in the work log. Put active work in its own record.

Use [SESSION_STATE_TEMPLATE.md](SESSION_STATE_TEMPLATE.md) for substantial work. Keep one active task record. Mark it complete or archive it when the task ends.

## 9. End-of-session protocol

Before stopping or handing work to another agent:

1. Ensure the repository is in a safe, committed state. If work is incomplete, record exact uncommitted paths and why they remain.
2. Verify the current `main` SHA.
3. Record what changed and what did not change.
4. Record commands run and exact test outcomes.
5. Record CI state for the exact SHA, with the run URL.
6. Record live checks separately from mocks and unit tests.
7. Record blockers, failed approaches, open questions and owner actions.
8. Update the active task record and work log.
9. Update continuation context only if stable decisions, priorities or implementation facts changed.
10. Update project status and implementation audit when actual product state changed.
11. Give the next agent one clear first action.

Never say "everything is updated" if a required record was not updated.

## 10. Git and recovery rules

- Work on `main` only. Do not create branches or pull requests for routine work.
- Fetch immediately before committing.
- Use the exact current SHA as the commit parent and expected ref SHA.
- Never force-push, reset, rewrite history or move `main` backwards.
- If the expected-SHA update fails, stop. Fetch the new head and inspect the difference.
- Do not retry a non-idempotent external action after timeout until provider state has been reconciled.
- Do not delete data based on incomplete discovery.
- Do not remove a resource unless the owner requested it or an approved cleanup plan covers it.

## 11. Stop conditions

Stop and ask the owner when:

- A change conflicts with an accepted security or product decision.
- Required credentials, permissions or live resources are missing.
- A destructive action or production write is required but not authorised.
- Repository state changes unexpectedly.
- A partial scan could cause deletion or data loss.
- The safe implementation depends on an unrecorded product decision.
- Evidence cannot support a claim the owner expects to rely on.

Do not guess around these conditions.
