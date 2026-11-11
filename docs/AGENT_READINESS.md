# New-Agent Readiness Contract

**Audit date:** 2026-11-12  
**Audited base:** 7d12d160226a248b907699744eab8c556138ddf4  
**Readiness:** Ready for supervised read-only analysis and bounded code changes after startup checks. Not ready for autonomous production operations.

## What a fresh agent can do

With read access to this private repository, an agent can recover the product mission, architecture direction, security rules, engineering workflow, current implementation limits and next engineering milestone. The repository includes a Python package, CLI, unit tests, CI configuration and handoff documents.

The repo alone does **not** provide:
- ChatGPT connector permissions or credentials;
- an application GitHub token (ODP_GITHUB_TOKEN);
- access to the owner's other private repositories;
- local databases, environment variables or machine state;
- a trusted owner/agent authentication host;
- a production agent runtime or hardened sandbox.

The owner must separately grant the agent repository access and any target-repository read access. Never paste tokens into chat, prompts, issues or committed files.

## Required startup checklist

1. Confirm this is tanushgargjanuary-bot/all-my-repositories.
2. Fetch main; record the full SHA. Ignore every historical SHA as a current-head claim.
3. Read AGENTS.md.
4. Read docs/CONTINUATION_CONTEXT.md, docs/CENTRAL_HUB_MODEL.md, docs/AGENT_OPERATING_PROTOCOL.md, this file and docs/NEXT_AGENT_PROMPT.md.
5. Read docs/PROJECT_STATUS.md, docs/IMPLEMENTATION_AUDIT.md, docs/NEXT_AGENT_PLAN.md, docs/PRODUCT_SPEC.md, docs/SECURITY.md and relevant decision records.
6. Inspect actual source, tests, pyproject.toml, workflows and recent commits. Resolve any documentation/code conflict in favour of current code and tests.
7. Set up Python 3.11 or newer. Run:

   python -m pip install -e .
   PYTHONPATH=src python -m unittest discover -s tests -v
   odp --help

8. Check CI for the exact current SHA. Do not infer CI status from a previous commit.
9. Write a bounded task record using docs/SESSION_STATE_TEMPLATE.md before substantial changes.
10. Start with the first incomplete milestone in docs/NEXT_AGENT_PLAN.md. Do not invent a new roadmap.

If any required file, dependency, permission or test command is unavailable, report it as a blocker. Do not silently skip the check.

## Current implementation boundary

Implemented local foundations include:
- GET-only GitHub repository metadata discovery and local portfolio commands;
- provider-neutral registry and discovery contracts;
- bounded local metadata discovery;
- immutable-revision, bounded GitHub source inspection;
- a separate SQLite portfolio workflow store for scan history, snapshots, grants, tasks, proposals, approval state and context packets;
- an authenticated service facade that depends on a trusted host authenticator;
- local health, backup, restore, consistency and audit support.

Important incomplete integration:
- scan history is not wired into odp discover-github;
- workflow APIs are not exposed through CLI or network service;
- task state is split between PortfolioWorkflowStore and orchestration.TaskManager / SecurityStore;
- no live account-wide inventory or source inspection has been run by the application;
- no external agent runtime, hardened process sandbox or production GitHub write adapter exists;
- workspace path checks do not eliminate hostile filesystem races;
- task budget is recorded but not enforced as actual usage/cost accounting;
- audit hash chain is not immutable against a privileged database administrator;
- SQLite state is single-host and has no cross-database transaction guarantee.

Do not call this a production control plane or claim an end-to-end agent workflow exists.

## Authority and safety rules

- Repository read access is not authority to write to target repositories.
- Agent registration is not authorisation.
- Never trust actor IDs or roles supplied by an agent payload. Only a trusted host may derive identity from a verified session.
- Never expose raw provider credentials to agents.
- Do not expose low-level PortfolioWorkflowStore methods to untrusted callers.
- Keep discovery read-only. Never execute repository code during inspection.
- Partial scans never prove deletion.
- No merge, deployment, deletion, permission change or secret operation without explicit owner approval.
- Never use a read-then-write GitHub ref update as compare-and-swap.
- Reconcile uncertain external outcomes before retry.
- Follow main-only, forward-only, expected-SHA guarded Git workflow in AGENTS.md.
- Add tests for success, boundary, failure and security paths. Report exact evidence.

## First engineering milestone

Integrate the existing scan ledger and immutable source snapshots into the actual CLI discovery workflow. Expose scan history and source inspection through a usable, trusted local interface. Preserve partial-scan safety. Then reconcile duplicate task stores before building further orchestration features.

Acceptance requires an end-to-end command, integration tests, exact-SHA CI evidence and honest live-verification status. Do not implement a GitHub write adapter unless provider-side concurrency, idempotency and recovery can be guaranteed.

## Handoff output

At the end of each substantial task, update the active task record, work log and only the status/context documents whose facts changed. Report:
- exact base and final SHA;
- files and behaviour changed;
- commands and test results;
- CI run URL for the exact SHA;
- live checks separately from mocks;
- security impact and limitations;
- next exact action and owner action required.

**Bottom line:** The repository can transfer project context and working rules. It cannot transfer credentials, permissions, local state or hidden chat history.