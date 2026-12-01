# Development Workflow

## Mandatory repository rules

- Work on `main` only.
- Do not create branches or pull requests for routine work.
- Re-fetch the latest `main` before editing.
- Do not force-push, reset or rewrite history.
- Use expected-SHA protection when updating the branch.
- If the branch head changes unexpectedly, stop, re-fetch and reconcile.
- Never expose secrets.
- Never claim tests passed without evidence.

## 1. Understand the task

Before editing:
1. Read `AGENTS.md`.
2. Read the relevant product, architecture, phase and security docs.
3. Inspect the current implementation and tests.
4. Identify the user-visible workflow.
5. Define acceptance criteria.
6. Identify security, privacy, data and migration risks.
7. Keep scope to the smallest complete outcome.

## 2. Inspect repository state

Record:
- current `main` SHA;
- uncommitted changes in the working copy, if using a local clone;
- relevant files and dependencies;
- current tests and CI state;
- any open or unresolved work.

Do not rely on a prior chat summary instead of checking the repository.

## 3. Implement

- Keep provider-specific code in adapters.
- Use public module interfaces.
- Validate external input.
- Preserve data provenance.
- Use stable identifiers.
- Bound timeouts, retries, payload sizes and resource use.
- Make state changes idempotent where possible.
- Add schema migrations for persistent changes.
- Fail closed for authorisation.
- Preserve last known-good data on partial failure.
- Avoid speculative abstractions and empty placeholders.

## 4. Test

Run focused tests first, then the full gate:
```bash
PYTHONPATH=src python -m unittest tests.test_your_area -v
make check      # formatting, lint, strict typing and coverage floors, as in CI
```

Test success, failure, edge cases, permissions, partial results, concurrency and recovery as relevant. Use temporary databases and synthetic data.

## 5. Review

Before commit:
- inspect the full diff;
- check for secrets and personal data;
- verify documentation and examples;
- confirm no unrelated files changed;
- verify test results;
- confirm no unsupported claims;
- consider migration and rollback impact.

## 6. Commit (main, or the branch you were assigned)

Create a commit whose parent is the exact latest `main` SHA. Update `main` with an expected-SHA lease. Do not force update. If the lease fails, inspect the new head and rebase the intended change by creating a new forward commit only after review.

## 7. Verify after commit

- Fetch the branch head again.
- Confirm it equals the new commit.
- Run or inspect CI for that exact SHA.
- Inspect job logs when a check fails.
- Update status, audit, handoff and changelog as appropriate.

## 8. Completion report

State:
- user-visible result;
- exact usage or command;
- files changed;
- commit SHA;
- tests and exact outcomes;
- CI run and exact SHA;
- live provider evidence, if any;
- security and data impact;
- limitations and next action.

Do not call a feature complete if only the design or interface exists.
