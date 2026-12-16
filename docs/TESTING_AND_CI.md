# Testing and Continuous Integration

## Purpose

Tests are the minimum evidence that code behaves as expected under the tested conditions. They do not prove production readiness or live provider compatibility.

## Install development tools

After activating the virtual environment and installing the package, install the pinned test and CI tools:

```bash
python -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
```

This installs the exact versions and verifies their published file hashes. PyYAML is a development dependency used by workflow validation and tests; it is not a runtime dependency of the package.

## Local test command

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

After editable installation, also check:
```bash
odp --help
```

The CI workflow is `.github/workflows/ci.yml`. It:
- runs on push and pull request events;
- uses Ubuntu;
- sets a ten-minute job timeout;
- sets `PYTHONPATH=src`;
- runs on Python 3.11 and 3.12;
- runs static analysis with `python -m ruff check src tests tools`
  (configuration lives in `pyproject.toml`; rule set `F`, `E9`, `B`);
- runs `python -m unittest discover -s tests -v`;
- smoke-tests the CLI with `python -m odp_core.cli --help`;
- rejects committed secret-shaped content in tracked files with
  `python tools/check_secrets.py`;
- grants only `contents: read` to the workflow token;
- pins the checkout and setup-python actions to full commit SHAs.

Run the same gates locally before pushing:

```bash
python -m ruff check src tests tools
PYTHONPATH=src python -m unittest discover -s tests
python tools/check_secrets.py
```

`tools/check_secrets.py` reuses the redaction patterns from
`odp_core.redaction` but only fails on **high-confidence** labels (known token
formats, private-key blocks, URL-embedded passwords). The broader
`generic-assignment` pattern is used at runtime for redaction and is excluded
from the commit gate because it matches ordinary source text. Findings print the
pattern label, never the matched value.

## Current test modules

| Test file | Main area |
|---|---|
| `test_adapter_contract.py` | Shared discovery adapter contract and conformance |
| `test_discovery_cli.py` | Discovery CLI behaviour |
| `test_durable_security.py` | Durable grants, approvals and audit |
| `test_github_discovery.py` | GitHub read-only client |
| `test_local_discovery.py` | Local metadata scanner |
| `test_operations.py` | Health, backup, restore and operational checks |
| `test_orchestration.py` | Agent, task and controlled execution foundations |
| `test_policy_and_config.py` | Policy and configuration |
| `test_project_intelligence.py` | Profiles and knowledge store |
| `test_provider_registry.py` | Provider-neutral registry persistence |
| `test_diagnostics.py` | Structured JSON logging, redaction and event fields |
| `test_state_machine.py` | Declared task transition graph and terminal states |
| `test_timeouts.py` | Deadline enforcement and cooperative cancellation |
| `test_regressions_fleet_consistency.py` | Lease timezone isolation, consistency against real stores, task revival |
| `test_terminal_contract.py` | Terminal/CLI argument contracts and local portfolio end-to-end |
| `test_cli_boundary.py` | CLI configuration wiring, exit codes and serve authentication |
| `test_secret_gate.py` | High-confidence redaction split and the commit gate |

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

The next agent should inspect the current tests and add targeted cases for:
- GitHub pagination completeness and account-wide scan behaviour;
- rename detection and stable native identity;
- partial scan not deleting or deactivating unseen resources;
- local filesystem permission errors and concurrent replacement/removal;
- cyclic metadata and non-finite JSON values;
- registry migrations, concurrent writers and rollback;
- interrupted action recovery and cross-store failure windows;
- CLI commands executed against disposable databases from a clean installation.

## Test report template

For each milestone, report:
- exact commit SHA;
- exact command;
- pass/fail result and test count;
- CI workflow run ID and URL;
- live integration test scope, if any;
- tests not run and why;
- known gaps.
