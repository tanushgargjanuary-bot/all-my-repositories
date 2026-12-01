# Testing and Continuous Integration

## Purpose

Tests are the minimum evidence that code behaves as expected under the tested conditions. They do not prove production readiness or live provider compatibility.

## Local test command

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

After editable installation, also check:
```bash
odp --help
```

The CI workflow is `.github/workflows/ci.yml`. It:
- runs on push and pull request events, cancelling superseded runs on the same ref;
- uses Ubuntu 24.04 with a ten-minute job timeout;
- runs on Python 3.11 and 3.12 (the package declares `requires-python >=3.11` and has no
  runtime dependencies, so the matrix is cheap);
- sets `PYTHONPATH=src` and caches pip downloads;
- installs with `python -m pip install -e ".[dev]"` (the test suite needs `hypothesis`,
  which lives in the `dev` extra);
- runs, in order: `ruff format --check src tests`, `ruff check src tests`,
  `mypy src/odp_core`, `coverage run ... -m unittest discover -s tests -v`,
  `coverage report --fail-under=90`, the per-module security floors below, and a CLI
  smoke test (`odp --help`, `odp config`, `odp init`, `odp health`);
- grants only `contents: read` to the workflow token;
- pins the checkout and setup-python actions to full commit SHAs.

`make check` runs the same gates locally; that is the intended pre-push step.

## Per-module coverage floors

An aggregate 90% can stay green while the modules that enforce authorisation are the
least covered, so these floors are separate CI steps:

| Module | Floor | Why |
|---|---|---|
| `secure_authorizer.py` | 95% | Every branch is an allow/deny decision |
| `security_store.py` | 95% | Grants, signed approvals and the audit chain |
| `policy.py` | 90% | The in-memory reference policy |
| `orchestration.py` | 88% | Task state, locks, budgets and execution gates |
| `redaction.py` | 90% | Secret-shaped content filtering |

## Current test modules

| Test file | Main area |
|---|---|
| `test_adapter_contract.py` | Shared discovery adapter contract and conformance |
| `test_cli_setup.py` | GitHub credential resolution, default data paths, file permissions |
| `test_cli_workflows.py` | `init`, `config`, `sync-security`, end-to-end operator workflow |
| `test_discovery_cli.py` | Discovery CLI behaviour |
| `test_durable_security.py` | Durable grants, approvals, exemption rules and audit chain |
| `test_execution_service.py` | Every gate in front of a real side effect |
| `test_github_discovery.py` | GitHub read-only client, retries and redirect refusal |
| `test_inspect_github.py` | Single-repository inspection at a pinned revision |
| `test_inspect_portfolio.py` | Bounded portfolio inspection and packet index |
| `test_local_discovery.py` | Local metadata scanner |
| `test_operations.py` | Health, backup, restore, consistency and operator resolution |
| `test_orchestration.py` | Agent lifecycle, task state and concurrency limits |
| `test_policy_and_config.py` | Policy engine and configuration parsing |
| `test_portfolio_scan_history.py` | Scan history, completeness and rename reconciliation |
| `test_portfolio_workflows.py` | Grants, tasks, proposals, patch safety and inspection |
| `test_project_intelligence.py` | Profiles and knowledge store |
| `test_properties.py` | Hypothesis invariants (redaction, paths, identity) |
| `test_provider_registry.py` | Provider-neutral registry persistence |
| `test_security_claims.py` | The security claims in these documents, asserted in code |

This table describes test focus, not test coverage completeness. Read each test file before claiming a behaviour is covered.

## Required test layers

### Unit tests
Test deterministic functions, validation, state transitions, error handling and data transformations without network access.

### Contract tests
Run the shared adapter conformance suite for every provider adapter. Validate malformed data, provider identity, duplicate IDs, timestamps, metadata limits and partial-state rules.

### Integration tests
Use fake transports or disposable local databases to test module boundaries, persistence, rollback, concurrency and restart behaviour.

### Live provider tests
Run only with owner approval and narrowly scoped credentials. Use read-only access and explicit resource scope. Never make a live write test against production resources.

### End-to-end tests
Exercise a user-visible workflow from CLI input through adapter, persistence and readable output. A unit test of each module separately is not an end-to-end test.

## Test quality requirements

For each new feature, cover:
- normal success;
- empty input and empty provider response;
- invalid and malformed input;
- permission denial;
- timeout and cancellation;
- transient provider failure;
- rate limits;
- partial pagination;
- duplicate and conflicting identity;
- concurrent changes;
- persistence failure and recovery;
- secret redaction;
- idempotent repeat execution;
- stale or outdated evidence.

Not every item applies to every feature. Document exclusions with a reason.

## Safe test data

- Use synthetic identifiers and fake tokens.
- Never use a real credential in a fixture.
- Use temporary directories and disposable SQLite files.
- Do not run destructive restore tests against real operational data.
- Do not execute untrusted repository code in the test runner.

## CI verification procedure

After a commit:
1. Read the exact commit SHA on `main`.
2. Locate the workflow run associated with that SHA.
3. Confirm the run completed successfully.
4. Inspect every job and step, not only the summary badge.
5. Record the run URL or ID and the tested SHA in the completion report.
6. If CI failed, inspect logs, fix the cause and verify the new SHA.

Do not say "CI passed" based on a previous commit or a local test run.

## Coverage gaps to address

Still open after the current hardening pass:
- concurrent writers against the *security* store's `consume_approval` and `append_audit`
  under a real multi-process workload (the tests use threads today);
- GitHub pagination completeness against a large account, and behaviour when a page is
  truncated mid-scan;
- local filesystem permission errors and concurrent replacement/removal;
- registry migration from a previous schema version (only fresh creation is tested);
- live provider contract tests (deliberately not automated: they need a real credential).

## Test report template

For each milestone, report:
- exact commit SHA;
- exact command;
- pass/fail result and test count;
- CI workflow run ID and URL;
- live integration test scope, if any;
- tests not run and why;
- known gaps.
