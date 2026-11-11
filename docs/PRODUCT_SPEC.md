# Product Specification — Personal Digital Operations Platform

**Status:** Product direction and acceptance criteria  
**Owner model:** Single user first  
**Primary objective:** One reliable place to discover, understand and coordinate the owner's digital projects, resources, agents and workflows.

## 1. Product outcome

The product must answer these questions with evidence:

- What digital resources and projects do I own or use?
- Where are they hosted?
- What does each project do?
- What is its current state?
- What changed recently?
- What is broken, stale, abandoned, duplicated or blocked?
- Which AI agents and tools can work on it?
- What work is in progress, and who is responsible?
- What actions can be performed safely?
- What requires my approval?
- What did the system actually do, and how was the result verified?

This is not just a repository list. It is a personal operations system for software projects and related digital assets.

## 2. Product principles

1. Deliver complete workflows before adding more infrastructure.
2. Read-only discovery comes before write operations.
3. Provider-independent core; provider-specific logic stays in adapters.
4. Evidence before claims. Mark facts as verified, observed, inferred, unknown or outdated.
5. Show incomplete scans. Never present partial results as complete.
6. Keep source systems authoritative. The platform stores references, observations and derived knowledge.
7. Deterministic code enforces permissions. LLMs do not grant themselves authority.
8. Use least privilege. Agents do not receive unrestricted provider credentials.
9. Local and low-cost operation is preferred. Do not add mandatory paid services without a clear benefit and owner approval.
10. Avoid premature distributed systems, microservices, Kubernetes and custom agent frameworks.
11. Every feature must have an acceptance test and a visible user outcome.
12. Do not call a module complete because its interface or tests exist.

## 3. Users and operating model

Initial user: the owner of this private repository.

Initial interface: CLI with readable tables and JSON output. A dashboard can follow once the data and workflows are reliable.

Initial deployment: local, single-user, single-host. No public network service by default.

Future integrations may include GitHub, GitLab, local folders, Notion, Vercel, cloud providers, APIs, databases, AI providers and agent runtimes. Add them only when the owner has a concrete use case.

## 4. Functional requirements

### 4.1 Account and resource connections

- Show connected providers and the identity used for each connection.
- Record scopes and access boundaries.
- Support connection health and credential expiry state without exposing secrets.
- Allow disconnect/revoke and re-authorisation.
- Never assume one integration's credentials are available to another runtime.
- Keep connection configuration separate from discovered resources.

**Acceptance:** The owner can see which provider connections exist, what each can access, when they were last checked and why a connection failed. No secret value is displayed or stored in plain text.

### 4.2 Discovery and inventory

- Discover all resources that the authorised connection can access.
- Support pagination until completion.
- Include private resources only when the credential grants access.
- Record provider-native ID, owner, name, description, visibility, default branch, archive state, canonical URL and timestamps where available.
- Record source, collection time, completeness, warnings and permission limitations.
- Detect renamed resources and preserve stable identity.
- Detect missing resources only after a complete scan. A partial scan must not mark unseen resources as deleted.
- Make repeat scans idempotent.
- Allow explicit exclusions and resource allowlists when required.
- Support incremental refresh where provider APIs permit it.

**Acceptance:** A first full scan imports all accessible repositories. The interface reports totals, private/public counts, archived counts, errors, skipped items and whether pagination completed. A second scan creates no duplicate resources. A partial scan does not delete or deactivate unseen resources.

### 4.3 Repository intelligence

For each repository, progressively collect:

- README and project description.
- Directory and file tree metadata.
- Language and framework signals.
- Dependency manifests and lockfiles.
- Build and test configuration.
- CI workflow definitions and latest run state.
- Open and closed issues and pull requests.
- Recent commit activity.
- Releases and tags.
- Security and dependency alerts where authorised APIs expose them.
- Project ownership, links, dependencies and related repositories.

Generate a project profile with evidence references and freshness timestamps. Separate extracted facts from inferred purpose or recommendations.

**Acceptance:** Every displayed claim has evidence, a source revision or observation time, and a status. Missing evidence stays unknown. The system does not claim tests pass unless it has actual test-run evidence.

### 4.4 Portfolio intelligence

- Group projects by active, paused, abandoned, blocked, at-risk and completed states.
- Identify stale repositories, missing documentation, failing CI, open high-priority issues and inactive work.
- Detect likely duplicates and shared dependencies. Suggestions require review.
- Track project milestones and next actions.
- Allow manual owner overrides with provenance.
- Show why a project received a status or risk label.

**Acceptance:** Every automated classification includes reasons and evidence. The owner can correct it. The system does not silently overwrite manual decisions.

### 4.5 Knowledge and memory

- Store decisions, investigations, failures, lessons and technical notes.
- Link knowledge to resources, commits, issues, tasks and evidence.
- Preserve author and timestamp.
- Search across the owner's portfolio.
- Mark outdated or superseded knowledge.
- Support export and backup.

**Acceptance:** A future agent can retrieve relevant project context without relying on an old chat transcript. Each record has provenance and can be traced to its source.

### 4.6 Agent registry and task management

- Register agents and runtimes with provider, model, capabilities, tool access, limits, reliability and cost metadata.
- Assign agents only to approved resources and actions.
- Create structured tasks with goal, scope, constraints, acceptance criteria, deadline and budget.
- Track queued, running, blocked, failed, completed and cancelled states.
- Store plans, tool activity summaries, outputs and verification evidence.
- Support owner cancellation and approval.
- Do not treat an agent's self-declared capabilities as proof of trust.

**Acceptance:** An agent cannot access a resource or action outside its task grant. The owner can inspect task state, scope, cost and result evidence.

### 4.7 Development orchestration

- Prepare implementation plans from issues or owner requests.
- Delegate work to approved agents.
- Require tests and independent review.
- Inspect diffs and impact.
- Prepare commits or pull requests only when authorised.
- Verify CI and report exact commit and workflow evidence.
- Support maintenance and dependency updates.
- Keep human approval for high-risk operations.

**Acceptance:** Every execution has an exact target, expected revision, idempotency strategy, authorisation decision and independently verified result. Failed or ambiguous external actions enter reconciliation; they are not blindly retried.

### 4.8 Automation and monitoring

- Start with manual, owner-triggered workflows.
- Add schedules and event triggers only after restart recovery, cancellation, retry limits and alert delivery exist.
- Monitor provider connection health, sync age, CI, task state, backups and errors.
- Provide actionable alerts with evidence.
- Make every automation visible, pausable and auditable.

**Acceptance:** An automation can be paused or cancelled. It cannot exceed its action and resource scope. Retries are bounded and safe.

### 4.9 Security and governance

- Trusted identity from a host authenticator.
- Least-privilege provider credentials.
- Separate read and write scopes.
- Secret references rather than raw secrets in agent context.
- Deterministic policy and approval checks.
- Audit decisions and actions.
- Resource classification and data minimisation.
- Backups, restore drills and key lifecycle.
- Sandboxed execution for untrusted code.
- Explicit owner approval for destructive or external write actions.

**Acceptance:** Unknown identity, scope or approval causes denial. No LLM can bypass deterministic policy. No production write capability is enabled until the required controls and tests exist.

### 4.10 Interfaces

CLI first. It must support:
- provider connection status;
- full and incremental discovery;
- inventory list, show, filter and search;
- project profile and evidence;
- portfolio summary;
- knowledge search;
- agent list and task status;
- health and backup operations.

A dashboard is a later milestone. Do not build it before the underlying data is real and useful.

**Acceptance:** The owner can complete the core inventory and project-inspection workflows without editing SQLite manually.

## 5. Non-functional requirements

- Safe defaults and read-only first.
- Explicit completeness and freshness.
- Stable identifiers and schema migrations.
- Bounded API calls, timeouts, retries and memory use.
- Clear errors with no secret leakage.
- Structured logs and auditable actions.
- Unit, integration, contract and end-to-end tests.
- Portable local setup.
- Reasonable operation without paid APIs.
- Graceful handling of provider outages and partial data.

## 6. Delivery order

1. Working GitHub connection and complete account inventory.
2. Inventory CLI: list, search, show, refresh and sync status.
3. Repeat-scan correctness, rename detection and partial-scan safety.
4. Repository metadata and source-tree intelligence.
5. CI, issue, PR and commit intelligence.
6. Portfolio views and evidence-backed risk/status.
7. Durable knowledge and cross-project search.
8. Agent connections and task management.
9. Controlled development orchestration.
10. Monitoring, automation and dashboard.

Do not start later stages until earlier stages have an end-to-end acceptance demo.

## 7. Release gate

A release is complete only when:
- a clean install works;
- documented commands work;
- an owner can complete the advertised workflow;
- tests cover success, failure, permissions and partial data;
- security limits are explicit;
- CI passes for the exact commit;
- evidence supports all completion claims;
- a new agent can resume from the repository documentation alone.


## 11. Central repository and agent control plane

This product is the central control plane for the owner's repositories and authorised agents. It must not remain a passive repository catalogue.

### Portfolio registry
- Discover repositories from configured providers.
- Assign stable hub resource IDs and preserve provider-native IDs separately.
- Track owner, name, URL, default branch, visibility, archive state, permissions, last observation and scan completeness.
- Support list, detail, search, filter, refresh, history and export.
- Preserve source-provider authority. The hub stores references, observations and derived knowledge.

### Project intelligence and context packets
- Build evidence-backed profiles for each repository.
- Collect bounded metadata about architecture, source tree, dependencies, setup, tests, CI, issues, PRs and recent activity.
- Track source revision, timestamp, provenance, confidence and freshness.
- Generate versioned context packets for agents.
- Include repository instructions, accepted decisions, known failures, limitations and next actions.
- Mark unknown and stale facts. Never treat an inference as a verified fact.

### Agent access and orchestration
- Register agent runtimes and capabilities.
- Grant access separately by agent, stable resource ID, action, data class and expiry.
- Create tasks with exact targets, base revisions, scope, acceptance criteria, deadline, budget and verification plan.
- Route actions through provider adapters and deterministic policy.
- Support approval, cancellation, conflict detection, independent verification and audit.
- Support multi-repository tasks only with per-target revisions, dependency order and partial-failure recovery.

### Control and security rules
- The hub is not a credential store or unrestricted proxy.
- Agents do not receive raw provider credentials.
- Agent registration never grants resource access.
- Read-only grants cannot perform writes.
- Unknown identity, target, scope or approval causes denial.
- LLM output cannot grant permissions or approve actions.
- Merge, deployment, deletion, permission changes and secret operations require explicit owner approval.
- No production write workflow is enabled until identity, key management, sandboxing, provider-side idempotency and recovery are verified.

### Release acceptance
The hub must demonstrate:
1. Complete, paginated inventory of all repositories visible to a configured provider identity.
2. Safe partial-scan behaviour and stable identity across rename.
3. Portfolio list/detail/search backed by persisted data.
4. Evidence-backed repository profiles and fresh context packets.
5. An agent restricted to its explicit repository and action grants.
6. A denied ungranted read or write, recorded in audit.
7. A task with exact targets, base revisions, approval and verification evidence.
8. Safe, independently verified multi-repository execution with honest partial-success reporting.

See [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md) for the full operating model and staged delivery plan.
