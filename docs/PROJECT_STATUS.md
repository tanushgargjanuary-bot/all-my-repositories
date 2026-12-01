# Project Status

**Status:** The local read-only portfolio workflow is usable; account-wide control and automated synchronization are not implemented.
**Last reviewed:** 2026-12-01
**Current work:** Security and operability hardening on branch `arena/1a04ba20-all-my-repositories`, based on `04c07365a9b84adb69500004a932feb687ef2f4b`.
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
- One-command first run: `odp init` creates every store, `odp config` prints the
  effective environment and paths, `odp sync-security` registers inventory resources
  (inactive) and `odp consistency` fails closed on cross-store drift.
- Ruff, strict source mypy, full-suite coverage and adversarial/property test layers
  configured as local/CI gates.

These are local foundations, not a production control plane or complete user workflow.

## Current quality-hardening evidence

Measured locally on 2026-12-01 after the current changes:

- `ruff format --check src tests`: pass (formatting was applied before this check).
- `ruff check src tests`: pass.
- `mypy src/odp_core`: pass, no issues in 20 source files.
- `PYTHONPATH=src coverage run --source=src/odp_core -m unittest discover -s tests`:
  324 tests passed across 19 test modules.
- `coverage report --fail-under=90`: pass at 92% total coverage.
- Per-module floors (CI-enforced): `secure_authorizer.py` 100%, `security_store.py` 97%,
  `policy.py` 92%, `orchestration.py` 89%, `redaction.py` 91%.
- `make check` runs all of the above in one command, and CI runs the same steps on
  Python 3.11 and 3.12.

The security findings fixed in this pass are recorded in
[IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md) and the exemption rule in
[ADR 0007](decisions/0007-code-defined-approval-exemptions.md).

The code-hardening commit `b545882` passed all CI gates in run
[43159278615](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159278615).
The workflow was subsequently refreshed to SHA-pinned Node 24 actions and a fixed
Ubuntu 24.04 runner. Follow-up commit `994e7ac` passed run
[43159480897](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43159480897).
Monotonic-deadline commit `97b5bd7` passed run
[43162140328](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43162140328).
The pushed preflight commit `20704e6` passed all local checks and GitHub Actions run
[43444753173](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/43444753173),
including the 90% coverage gate. The live inventory returned 26 repositories; all 26
packets were generated, with one explicitly incomplete under the content budget. A live
protection check reported the default branch API flag as unprotected but could not read
settings with the current credential, so its result was `unverified` and it did not
authorize any write.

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
