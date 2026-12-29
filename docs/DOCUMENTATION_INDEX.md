# Documentation Index

Use this page to find the correct source of project context. The source code and tests on the latest `main` remain authoritative for implemented behaviour.

## Start here

| Document | Read when |
|---|---|
| [Owner communication rules](OWNER_COMMUNICATION.md) | **Always.** How to report to the owner: simple bullets, only what matters, no code. |
| [Owner guide: .deb files, DistroBridge and stronger repo control](OWNER_GUIDE_DEB_AND_CONTROL.md) | The owner asks about installing a Debian package or making this repo control others. |
| [Mistake catalogue](MISTAKE_CATALOGUE.md) | Common and less common mistakes, the trap behind each, and the action that avoids it. Read before any risky change. |
| [Vetting a repository](REPO_VETTING.md) | "This repo looks amazing" — the four questions that decide it. |
| [Agent mistake log](AGENT_MISTAKE_LOG.md) | **Before removing or replacing anything the owner did not explicitly name.** Root causes and general rules from real mistakes. |
| [Automated channel](AUTO_CHANNEL.md) | Making Ultron advertise itself from facts, not marketing. |
| [Workspace upgrade](WORKSPACE_UPGRADE.md) | How to get monorepo control without merging: layout, manifest, one view. |
| [Monorepo decision](MONOREPO_DECISION.md) | Should every repo move into this one? Measured answer. |
| [Independent review prompt: monorepo](DECISION_PROMPT_MONOREPO.md) | You want a second model (no prior context) to judge the monorepo call. Self-contained brief, copy-paste ready. |
| [What the independent review changed](MONOREPO_REVIEW_GEMINI.md) | The verdict received, the two gaps it exposed (auto-discovery, maintenance), and where the review itself was wrong. |
| [Checking tools: what was run, what it found](CHECKING_TOOLS.md) | Eleven tools measured on this repo, with findings, rejections and the priority order. |
| [ULTRON blueprint v1.1 readiness review](ULTRON_BLUEPRINT_V1_1_REVIEW.md) | Before writing any code from the frozen blueprint: 7 contradictions that block Phase 1, the corrected SQL, and the amended gate wording. |
| [Publishing the modpack as one download](MODPACK_RELEASE.md) | "Why is there no release for the modpack, and how do people download the whole pack?" Explains the prerelease flag and the two honest pack shapes (link vs bundle). |
| [Workflow hardening: the full ledger](WORKFLOW_HARDENING.md) | Every scanner run, what each round found, and the one manual step left (create the `fleet` environment). |
| [GitHub security findings in plain words](SECURITY_FINDINGS_EXPLAINED.md) | What `template-injection`, `unpinned-uses` and `artipacked` mean, and why a private repo still needs them fixed. |
| [Formal methods and Lean](FORMAL_METHODS.md) | Whether a proof assistant helps here, what the exhaustive checker proves instead, and the bug it found. |
| [Hybrid architecture: which pairs to vendor](HYBRID_ARCHITECTURE.md) | Whether to combine the merge and the workspace, which pairs qualify, and which are refused. |
| [Bug hotline: spoken bug to running fix](BUG_HOTLINE.md) | Reporting a bug in Ultron and getting the fix into the running app — including what cannot be automatic. |
| [Rust port plan](RUST_PORT_PLAN.md) | Moving a measured hot spot to Rust, without rewriting the program. |
| [Ultron review and Roamies](ULTRON_REVIEW.md) | Ultron's true state, harder testing, and what can safely be taken from Roamies. |
| [Running it on Windows](WINDOWS.md) | Working on a Windows machine and using the converter there. |
| [Converter web app and free hosting](CONVERTER_WEB_APP.md) | Running or publishing the drag-and-drop `.deb` → Arch converter. |
| [TLauncher .deb on Arch](TLAUNCHER_ON_ARCH.md) | Running a downloaded Debian package (TLauncher) on an Arch machine. |
| [Continuation context](CONTINUATION_CONTEXT.md) | Canonical project state, owner expectations, decisions, limitations and next milestone. |
| [New agent readiness contract](AGENT_READINESS.md) | Readiness limits, startup checks, permissions and known gaps for a fresh agent. |
| [New agent startup prompt](NEXT_AGENT_PROMPT.md) | Copy-ready instructions for a new AI coding agent. |
| [Agent operating protocol](AGENT_OPERATING_PROTOCOL.md) | Session lifecycle, evidence labels, failures, decisions and handoff rules. |
| [Repo working model](REPO_WORKING_MODEL.md) | **How work actually moves through this Hub:** bundle delivery into sibling repos, the two credential planes, target-CI anatomy (lean deps, proof gate, ceilings, map semantics), and the local-replica method for diagnosing CI you cannot read logs from. Measured 2026-12-27; re-measure before quoting. |
| [Session state template](SESSION_STATE_TEMPLATE.md) | Reusable task and handoff record for substantial work. |
| [Project work log](WORK_LOG.md) | Durable session milestones, corrections and open work. |
| [README](../README.md) | Repository summary, setup and entry point. |
| [Agent instructions](../AGENTS.md) | Mandatory rules before any repository change. |
| [AI handoff](AI_HANDOFF.md) | Full project handoff. |
| [Product specification](PRODUCT_SPEC.md) | Product outcomes and acceptance criteria. |
| [Implementation audit](IMPLEMENTATION_AUDIT.md) | What actually exists. |
| [Project status](PROJECT_STATUS.md) | Current delivery state. |
| [Next agent plan](NEXT_AGENT_PLAN.md) | Ordered engineering work. |

## Product and architecture

- [Vision](VISION.md)
- [Product specification](PRODUCT_SPEC.md)
- [Architecture](ARCHITECTURE.md)
- [Roadmap](ROADMAP.md)
- [Limitations and risks](LIMITATIONS.md)

## Security, agents and data

- [Security policy](SECURITY.md)
- [Threat model](THREAT_MODEL.md)
- [Data governance](DATA_GOVERNANCE.md)
- [Data model and storage boundaries](DATA_MODEL.md)
- [Agent policy](AGENT_POLICY.md)
- [Operating rules](OPERATING_RULES.md)
- [Phase 1.5 security](PHASE_1_5_SECURITY.md)

## Setup and operations

- [Getting started](GETTING_STARTED.md)
- [CLI reference](CLI_REFERENCE.md)
- [Testing and CI](TESTING_AND_CI.md)
- [Development workflow](DEVELOPMENT_WORKFLOW.md)
- [Phase 6 and 7 operations and interfaces](PHASE_6_7_OPERATIONS_AND_INTERFACES.md)

## Implementation phases

- [Phase 2 — Discovery](PHASE_2_DISCOVERY.md)
- [Phase 3 — Intelligence](PHASE_3_INTELLIGENCE.md)
- [Phases 4 and 5 — Orchestration](PHASE_4_5_ORCHESTRATION.md)
- [Phase 8 — Integrations](PHASE_8_INTEGRATIONS.md)
- [Integration development guide](INTEGRATION_DEVELOPMENT.md)

## Decisions and history

- [Changelog](CHANGELOG.md)
- [Decision 0001 — Modular monolith](decisions/0001-modular-monolith.md)
- [Decision 0002 — Provider-independent core](decisions/0002-provider-independent-core.md)
- [Decision 0003 — Human approval for high-risk actions](decisions/0003-human-approval-for-high-risk-actions.md)
- [Decision 0004 — Durable local security store](decisions/0004-durable-local-security-store.md)
- [Decision 0005 — Evidence-backed project intelligence](decisions/0005-evidence-backed-project-intelligence.md)
- [Decision 0006 — Agent tasks and controlled execution](decisions/0006-agent-task-and-controlled-execution.md)
- [Decision 0007 — Code-defined approval exemptions](decisions/0007-code-defined-approval-exemptions.md)
- [Decision 0008 — Operational hardening: state machine, deadlines, diagnostics](decisions/0008-operational-hardening-batch.md)
- [Decision 0009 — Owner approval delegation and governed promotion](decisions/0009-owner-approval-delegation.md)

## Registry and external inventory

- [Repository inventory snapshot](../registry/repositories.md)

## Documentation rules

- Label implementation, partial implementation, planned work and non-goals separately.
- Link claims to code, tests or live evidence where possible.
- Do not duplicate the product vision across phase documents.
- Update the relevant source document and this index when adding a new document.
- Review status and command examples against current source.
- Keep secrets, personal data and private local paths out of documentation.
- When documents conflict with code, inspect and correct the documentation. Do not silently assume the most optimistic statement is true.


## Central hub

| Document | Read when |
|---|---|
| [Central Hub Model](CENTRAL_HUB_MODEL.md) | Product mission, control-plane boundaries, agent permissions, multi-repository operations and acceptance tests. |
| [Continuation Context](CONTINUATION_CONTEXT.md) | Canonical current project state and next priority. |
| [Next Agent Prompt](NEXT_AGENT_PROMPT.md) | Copy-ready startup instructions for a new coding agent. |

- Portfolio workflow implementation: src/odp_core/portfolio_workflows.py — scan history, source snapshots, agent grants, tasks, workspaces, approvals and context packets.
