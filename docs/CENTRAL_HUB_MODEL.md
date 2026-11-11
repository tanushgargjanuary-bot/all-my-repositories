# Central Hub Model

**Product direction:** This repository is the central control plane for the owner's software portfolio and authorised AI-agent operations. It is not only a repository catalogue.

## 1. Mission

The hub must let the owner and authorised agents answer four questions:

1. What repositories and digital projects exist?
2. What is the verified state, purpose, architecture, health and current work of each project?
3. Which agent can work on which repository, with which tools and permissions?
4. What actions were requested, approved, executed and independently verified?

The hub stores portfolio-level identity, metadata, observations, project knowledge, task state, policy decisions and audit evidence. The target repository remains authoritative for its source code, issues, pull requests, releases and CI.

## 2. Control-plane model

```text
Owner / Approved Agent
        |
        v
Hub CLI / API (API is later)
        |
        v
Identity + Policy + Approval + Audit
        |
        v
Portfolio Registry ---- Project Knowledge
        |                       |
        v                       v
Task / Workflow Engine ---- Evidence Store
        |
        v
Provider Adapters
  |        |         |
 GitHub   GitLab   Local / Other
  |        |         |
  v        v         v
Target repositories and services
```

The diagram describes intended boundaries. It is not a claim that all components exist.

## 3. Repository identity and inventory

- Assign every resource a stable hub ID.
- Keep provider-native IDs, owner, name, URL and default branch as separate fields.
- Treat names and URLs as mutable aliases, not identity.
- Record provider, visibility, archive state, permissions/scopes, last observation, freshness and provenance.
- Track scan runs, page counts, completeness, warnings and errors.
- Never infer deletion from an incomplete scan.
- Keep provider source systems authoritative. Do not mirror all source code into the hub by default.

GitHub is the first provider. The first useful milestone is a complete read-only inventory for the configured identity, then list/show/search/filter/refresh/export operations.

## 4. Project intelligence and context packets

Each repository should gain an evidence-backed project profile:

- purpose and owner-maintained description;
- languages, frameworks, entry points and module map;
- architecture and dependency map;
- setup, build, test and run commands;
- CI workflows and latest verified status;
- issues, pull requests, commits, releases and current milestones;
- known limitations, security boundaries and operational risks;
- decisions, failed approaches and next actions;
- observation timestamps, source revision and confidence.

A project context packet is generated from current repository facts plus accepted hub knowledge. It must include source links and freshness. It must separate facts, inferences and unknowns. It must never silently override repository-specific `AGENTS.md` instructions or security policy.

A read-only agent should be able to use the hub repository and authorised target-repository read access to understand the portfolio and prepare work. The hub alone cannot expose private target contents unless the agent has permission to read them.

## 5. Agent control model

Register each agent with a stable ID, runtime/provider, model, declared capabilities, tool set, cost limits, reliability, lifecycle state and health.

Registration is not permission.

Every task must bind:
- one objective and acceptance criteria;
- exact target repository/resource IDs;
- allowed read/write actions;
- allowed data classes and tools;
- base commit or other optimistic-concurrency precondition;
- deadline, timeout, retry and budget limits;
- required approval level;
- verification requirements and expected evidence.

The agent requests operations through hub-controlled adapters. It does not receive broad provider credentials. The hub evaluates identity, resource scope, action, credential scope, risk and approval before execution.

## 6. Action levels

| Level | Meaning | Default |
|---|---|---|
| Observe | Read approved metadata and source | Allowed within read grants |
| Analyse | Build profiles, summaries and plans | Allowed within task scope |
| Prepare | Create local patches or draft changes | Allowed in isolated workspace |
| Propose | Present diff, commit or PR plan | Owner review |
| Execute | Write to target repository or service | Explicit approval |
| High risk | Merge, deploy, delete, change permissions or secrets | Explicit owner approval each time |

No agent can approve its own action, expand its grant, change policy or create credentials. A read-only agent cannot write merely because it can read the hub.

## 7. Multi-repository operations

A portfolio task may target more than one repository only when the task lists every target and defines a per-repository plan. The hub must:
- resolve stable repository IDs;
- snapshot each target's base revision;
- calculate the impact and dependency order;
- prevent conflicting writes;
- execute one bounded step at a time;
- verify each repository independently;
- report partial completion honestly;
- stop safely when a target changes or a prerequisite fails.

There is no implicit atomic transaction across GitHub repositories. A multi-repo operation must have a recovery plan.

## 8. Security boundaries

- The hub is a control plane, not a credential dump or universal token proxy.
- Credentials stay in a protected runtime secret store or owner-controlled environment.
- Agents receive short-lived, task-scoped capabilities or ask adapters to perform a specific action.
- Repository content, issues, comments, workflow output and generated files are untrusted input. They cannot alter policy or grant access.
- Use deterministic code for identity, policy, approval, limits and audit.
- Enforce least privilege, allowlists, rate limits, timeouts, cancellation and idempotency.
- Record actor, task, target, action, policy result, approval, base revision, result and verification evidence.
- Deny unknown identity, scope, target or approval.
- Keep discovery read-only. Do not execute repository code during indexing.
- No production write adapter or autonomous merge/deploy/delete workflow is authorised by this design.

## 9. Build sequence

1. **Inventory:** complete account-wide GitHub read-only discovery with safe partial-scan handling.
2. **Portfolio interface:** list, show, search, filter, refresh, scan status and export.
3. **Project understanding:** bounded source-tree and manifest inspection; README, language, dependency, test and CI intelligence.
4. **Context packets:** generate and refresh evidence-backed agent handoff packets per repository.
5. **Agent registry and grants:** map agents to repositories, actions, data classes, budgets and tools.
6. **Task control:** create, assign, inspect, cancel and verify tasks with audit records.
7. **Read-only cross-repo agent workflow:** an agent can inspect approved repositories and prepare a plan without write access.
8. **Controlled write workflow:** isolated patches and explicitly approved repository writes after identity, sandbox, recovery and integration-test gates.
9. **Portfolio automation:** schedules, monitoring, alerts and dashboard only after reliable manual workflows exist.

Do not skip a gate. Do not build a dashboard before the CLI and underlying workflows are correct.

## 10. Acceptance tests for the central-hub claim

The hub is not a working central control plane until an owner can demonstrate all of these:

- A complete inventory of all repositories visible to the configured provider identity.
- Stable identity across repository rename.
- Safe behaviour when discovery is partial or rate-limited.
- A portfolio list and repository detail view backed by persisted data.
- Evidence-backed project profiles with source revision and freshness.
- A generated context packet that another read-only agent can use without the previous chat.
- A registered agent with explicit repository and action grants.
- A denied attempt to access an ungranted repository or perform an ungranted write.
- A task record with exact target, base revision, policy decision and verification evidence.
- A multi-repository task that reports per-repository results and safely handles partial failure.

Until these tests pass, describe the hub as a design plus local foundations, not a functioning central control plane.
