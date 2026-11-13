# Project Status

**Status:** The local read-only portfolio workflow is usable; account-wide control and automated synchronization are not implemented.
**Last reviewed:** 2026-11-11
**Current work:** Quality hardening on active branch `arena/c23bfe06-all-my-repositories`, based on `5c48a6716b0ae8f8ec5f8cc5844bc59b4acfa2a4`.
**Authoritative handoff:** [AGENT_READINESS.md](AGENT_READINESS.md)
**Quality acceptance and measured gates:** [QUALITY_PLAN.md](QUALITY_PLAN.md)

## Product direction

This repository is intended to become the central control plane for the owner's
repositories and authorised AI agents: discover and inventory projects, maintain
evidence-backed context, manage scoped agent grants and tasks, and mediate approved
actions. Target repositories remain authoritative for their source, issues, pull
requests, CI and releases. See [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md).

## Implemented local foundations

- Python package, local CLI, configuration, deterministic policy and tests.
- SQLite grants, approvals, task/workflow state and hash-chained audit records.
- GET-only GitHub metadata discovery and bounded metadata-only local filesystem discovery.
- Provider-neutral contracts and versioned registry with atomic batch persistence.
- GitHub credential status and read-only default-branch protection preflight; scan
  history/completeness, inventory summary, rename detection, export, bounded portfolio-wide
  immutable-revision inspection, secret-pattern redaction and source-linked context packets.
- Evidence-backed project knowledge, agent/task/approval foundations, execution
  reconciliation, health checks, backups and non-destructive restore.
- Ruff, strict source mypy, full-suite coverage and adversarial/property test layers
  configured as local/CI gates.

These are local foundations, not a production control plane or complete user workflow.

## Current quality-hardening evidence

Measured locally on 2026-11-11 after the current changes:

- `ruff format --check src tests`: pass (formatting was applied before this check).
- `ruff check src tests`: pass.
- `mypy src/odp_core`: pass, no issues in 20 source files.
- `PYTHONPATH=src coverage run --source=src/odp_core -m unittest discover -s tests`:
  286 tests passed.
- `coverage report --fail-under=90`: pass at 90.27% total coverage.

The code-hardening commit `b545882` passed all CI gates in run
[43159278615](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159278615).
The workflow was subsequently refreshed to SHA-pinned Node 24 actions and a fixed
Ubuntu 24.04 runner. Follow-up commit `994e7ac` passed run
[43159480897](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159480897).
Monotonic-deadline commit `97b5bd7` passed run
[43162140328](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43162140328).
The last pushed tip `a67fbe1` failed its GitHub coverage-floor step; formatting, lint,
type-checking and test execution passed. This branch adds regression coverage and the
read-only branch-protection preflight; local verification is green, and its commit will
receive a fresh Actions run. The live inventory returned 26 repositories; all 26 packets
were generated, with one explicitly incomplete under the content budget. A live protection
check reported the default branch as unprotected but could not read settings with the
current credential, so its result was `unverified` and it did not authorize any write.

## Not delivered as complete workflows

- Automatic/recurring inventory refresh or independently verified account-coverage
  guarantees. The latest scan returned 26 repositories; refresh it explicitly with
  `odp discover-github`.
- Cross-provider inventory guarantees, continuous synchronization or repository writes.
- Comprehensive automated source, dependency, architecture, CI, issue and PR analysis.
- Fresh per-repository context packets covering all evidence needed by another agent.
- End-to-end external agent delegation and independently verified work delivery.
- Production identity, protected secret storage, hard sandbox or production write
  adapters.
- Network API, dashboard, scheduler, worker, monitoring, alerts or hosted deployment.

## Security boundaries

- A trusted host must derive actor identity; never trust caller-supplied roles.
- Agent registration is not authorization. Grants must be resource-, action-, data-
  class- and expiry-scoped.
- Agents must not receive unrestricted provider credentials.
- Repository content, provider responses and tool output are untrusted; discovered code
  is not executed.
- Unknown identity, scope, approval or revision must fail closed.
- Do not enable production writes until identity, key management, isolation, approval,
  idempotency, independent verification and recovery gates pass.
- SQLite is single-host and execution cancellation is cooperative.

## Product implementation order

Follow [NEXT_AGENT_PLAN.md](NEXT_AGENT_PLAN.md): finish authorized read-only inventory
and partial-scan safety; complete portfolio operations; improve evidence-backed
repository intelligence and agent context; then implement narrowly scoped single-repo
agent workflows. Multi-repository writes and hosted infrastructure are deferred until
single-repository safety is established.
