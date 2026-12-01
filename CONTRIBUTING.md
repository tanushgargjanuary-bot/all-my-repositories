# Contributing

This is a private repository owned by a single operator, but it is maintained by
AI agents and humans in turn. The rules below exist so that a hand-off is safe.

## Before you change anything

1. Read `AGENTS.md` and `docs/DOCUMENTATION_INDEX.md`.
2. Read `docs/ARCHITECTURE.md`, `docs/SECURITY.md` and `docs/THREAT_MODEL.md` before
   touching anything under `src/odp_core/{security_store,secure_authorizer,policy,orchestration}.py`.
3. Inspect the current branch head and the tests that cover the area you are changing.

## Branches and review

`AGENTS.md` describes the owner's long-standing habit of committing directly to `main`.
When work is produced on a separate branch (for example by an agent session), it is
reviewed and merged rather than fast-forwarded into `main` by force. Either way:

- never force-push or rewrite published history;
- never move `main` backwards;
- one logical change per commit, with the test evidence in the message when a gate moved.

## The gate you must pass

```bash
make check      # formatting, lint, strict typing, coverage floors
```

`make check` is the same set of steps `.github/workflows/ci.yml` runs. If you cannot run
it, say so explicitly in your report rather than claiming it passed.

## Engineering expectations

- **Security controls are code, not data.** An approval requirement, a data
  classification or an automatic-action exemption must not be readable from a grant row,
  a request body or a config file. See `docs/decisions/0007-code-defined-approval-exemptions.md`.
- **Deny paths need tests.** A new authorization branch is not done until the denial has
  a test that asserts both the error and the absence of the side effect.
- **Module boundaries are real.** Do not write another module's tables; call its public
  API. `odp consistency` exists to detect drift, not to create it.
- **No new runtime dependencies** without an explicit decision record. The package
  currently has zero.
- **Documentation states what is true today**, including what is not implemented. Update
  `docs/PROJECT_STATUS.md` when a capability changes state.

## Reporting

Report what changed, which files, the exact commands you ran and their results, security
and compatibility impact, known gaps, and the commit SHA.
