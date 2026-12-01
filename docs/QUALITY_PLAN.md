# Quality Plan and Enforcement Gates

**Created:** 2026-11-11
**Status:** Local checks pass; the grant-owner authorization fix is awaiting CI.
This document is the acceptance record for the quality-hardening milestone.

## 1. Why this exists

The quality review found security and correctness defects and material gaps in
verification. The pre-change CI ran only `python -m unittest`; it did not enforce
linting, type checking or a coverage floor. Repository quality claims needed direct
tests and automated gates.

This document defines the gates. The rule is: **a gate that can be bypassed is not
a gate.** Every check below runs in CI on every push.

## 2. Defects found by the audit

| # | Severity | Defect | Evidence |
|---|---|---|---|
| 1 | P0 | `inspect_repository` accepts `main`, `HEAD`, tags and 39-char SHAs while the docs claim a single immutable commit SHA is pinned | accepted 7/7 non-SHA revisions |
| 2 | P0 | The audit hash chain is corrupted by concurrent writers | `audit_valid()` returned `False`; 150 rows, duplicate `previous_hash` |
| 3 | P0 | Read-only commands silently create empty databases and report exit 0 | `repos-list` on a non-existent path created it, printed `count: 0` |
| 4 | P0 | Passing one file as both `--db` and `--workflow-db` passes migration, then fails with a raw `OperationalError` | both stores used `PRAGMA user_version=1` |
| 5 | P0 | Target-repository file content, including committed secrets, is stored verbatim in the workflow DB and emitted in context packets | a planted `AWS_SECRET_ACCESS_KEY` appeared in both |
| 6 | P1 | 108 ruff findings, 44 mypy errors | `ruff check`, `mypy` |
| 7 | P1 | Scan-finalisation failure is swallowed by `except Exception: pass` | `cli.py` |

Coverage was initially below the configured 90% target and concentrated in
security-sensitive execution and failure paths. See the measured result below; do not
use historical figures as current evidence.

## 3. Gates

Every gate must be green for a commit to be considered verified.

### 3.1 Static analysis

- **ruff** with an explicit rule set: `E,W,F,I,B,S,UP,SIM,PIE,RUF,TRY,BLE,C4,DTZ`
  plus `ASYNC` and `S` (bandit). Configured in `pyproject.toml`, not in CI-only
  flags, so local runs match CI exactly.
- **mypy** in `strict` mode for `src/odp_core`. No `--ignore-missing-imports`
  escape hatch: the package has zero third-party dependencies, so strictness is
  achievable. `disallow_untyped_defs`, `warn_unreachable`, `no_implicit_optional`.

### 3.2 Test layers

| Layer | Purpose | Rule |
|---|---|---|
| Existing unit tests | Behaviour of each module | Must not regress |
| Adversarial tests | Claimed security properties are actually enforced | One test per claim in `docs/SECURITY.md` |
| Property tests (Hypothesis) | Invariants hold for all inputs, not chosen examples | Deterministic seed in CI |
| Concurrency tests | Serialisation guarantees hold under threads | Fixed iteration counts, no sleeps as synchronisation |

Property targets:
- registry: recording a batch twice is idempotent; `resource_id` is stable; a
  partial batch never yields an `observed` status.
- audit: the chain verifies after any interleaving of writers.
- reconcile: partial scans produce zero renames; complete scans detect exactly the
  renamed IDs.
- path safety: no accepted path escapes the workspace root.
- redaction: no known secret shape survives into stored content.

### 3.3 Coverage

Line coverage **≥ 90%** measured with `coverage.py`, enforced by
`--fail-under=90` in CI. Modules below 85% are called out in the status document
rather than quietly averaged away.

### 3.4 Honesty gates

- A documented security claim must name the test that proves it.
- A mock must never be described as live verification.
- `docs/SECURITY.md` and `docs/LIMITATIONS.md` must not assert an unenforced
  property. Defect 1 was exactly this failure.

## 4. Execution order

1. Fix P0 defects 1–5 with a regression test for each, written to fail first.
2. Add `pyproject.toml` tool configuration; make ruff and mypy pass.
3. Add the adversarial and property test layers.
4. Add `ci.yml` gates: ruff, mypy, coverage, full suite.
5. Raise coverage to the 90% floor by testing real gaps, not by excluding code.
6. Update status, audit, changelog and work log with measured numbers.

## 5. Non-goals

- No new product features in this milestone. Correctness of what exists comes
  first; the next feature milestone is recorded separately.
- No production write adapter.
- No claim of live verification until an owner-authorised token run happens.

## 6. Results — 2026-11-11

Local commands and observed results:

| Gate | Command | Result |
|---|---|---|
| Formatting | `ruff format --check src tests` | Pass |
| Lint | `ruff check src tests` | Pass |
| Strict typing | `mypy src/odp_core` | Pass; no issues in 20 source files |
| Full tests and coverage collection | `PYTHONPATH=src .venv/bin/coverage run --source=src/odp_core -m unittest discover -s tests` | 324 tests passed across 19 modules |
| Coverage threshold | `coverage report --fail-under=90` | Pass; 92% total |
| Security-module floors | `coverage report --include='*/secure_authorizer.py'` etc. (see `Makefile: gates`) | Pass; `secure_authorizer` 100%, `security_store` 97%, `policy` 92%, `orchestration` 89%, `redaction` 91% |
| One-command gate | `make check` | Pass; runs the same steps as CI |

The execution-service suite tests approval binding/replay, identity and resource scope,
expiry, idempotency, cost budgets, resource locks, adapter failures, failed verification,
reconciliation and elapsed-time enforcement. A fake monotonic clock proves that a slow
adapter cannot bypass the task deadline even when authorization uses an injected wall
clock; malformed persisted naive deadlines fail closed. A targeted security review also
found that grant revocation trusted the supplied owner ID for audit but did not bind it to
the grant creator; the SQL update now checks `created_by` atomically, and a service-level
test proves a different owner cannot revoke it. Additional tests exercise provider
contracts, GitHub transport/rate-limit errors, cross-store invariants, workflow approval
expiry, workspace path safety and inspection bounds.

The CI workflow installs the pinned development tools and runs formatting, Ruff, strict
mypy, all tests under coverage, the 90% floor, the per-module security floors and a CLI
smoke test on Python 3.11 and 3.12. The code-hardening commit
`b545882` passed GitHub Actions run [43159278615](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159278615), including every gate. The workflow was then refreshed to current SHA-pinned Node 24 actions and a fixed Ubuntu 24.04 runner. Follow-up commit `994e7ac` passed all gates in run [43159480897](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159480897). Monotonic-deadline follow-up commit `97b5bd7` passed CI run
[43162140328](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43162140328).
Owner-bound revocation, first-run workflow, portfolio inspection, GitHub connection
status and branch-protection preflight are locally verified. The pushed commit `20704e6`
passed GitHub Actions run [43444753173](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43444753173),
including formatting, lint, strict typing, tests and the coverage floor. The local suite
passes 324 unittest cases at 92% total coverage. A live branch-protection preflight
reported the default branch API flag as false but could not read settings with the current
credential, so returned `unverified` and enabled no writes. Live inventory scans returned
26 repositories with no warnings. All 26 source packets were generated; one was explicitly
incomplete under the content budget. No production write was made.

## 7. Remaining implementation plan

1. Verify this workflow on the exact committed branch tip and record the actual CI SHA
   and URL; fix any CI-only or clean-install failures before continuing.
2. Continue the product sequence in `NEXT_AGENT_PLAN.md`: owner-authorized complete
   inventory and partial-scan safety; complete portfolio operations; evidence-backed
   repository intelligence and context; then single-repository agent workflows.
3. Keep production writes deferred until identity, credential protection, isolation,
   independent verification, idempotency and recovery are demonstrated end to end.
4. Keep the 90% coverage gate; add tests to real behavior and failures rather than
   excluding modules or weakening policy checks.
