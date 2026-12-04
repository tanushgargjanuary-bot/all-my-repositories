# Architecture

## Direction
Build a provider-independent modular monolith. Keep clear module boundaries and contracts. Deploy as one application until scale, reliability or security needs justify separation.

GitHub is the first major adapter. It is not the core data model.

## Logical components
- Interfaces: CLI first; API and dashboard when justified.
- Core: identity, configuration, policy evaluation, resource identity, task lifecycle and audit.
- Modules: discovery, project intelligence, knowledge, agent registry, orchestration, automation, monitoring and recovery.
- Adapters: GitHub, GitLab, local filesystem, Notion, Vercel, cloud providers, databases, APIs and AI runtimes.
- Storage: structured records, operational database, evidence references and append-oriented audit records.

These are logical boundaries, not separate services.

## Module contract
Each module defines one responsibility, public input/output contracts, owned data and migrations, required capabilities, error and timeout behaviour, tests and health signals. Modules must not access another module's private tables or files. Avoid circular dependencies.

## Adapter contract
The shared discovery contract is defined in `src/odp_core/provider_contracts.py`. Every adapter declares a stable lowercase provider slug and implements the runtime-checkable `DiscoveryAdapter` protocol. Its `discover()` method returns a `DiscoveryBatch` of provider-matched `ResourceObservation` values.

The batch and observation constructors validate shape, identity uniqueness, classification, status, timestamps, metadata and partial-state consistency. Call `validate_adapter_batch(adapter, batch)` immediately after discovery and before persistence. Use the reusable conformance tests in `tests/test_adapter_contract.py` for every provider.

The contract validates data at the boundary. It is not a sandbox and cannot prove that adapter code has no hidden side effects. Keep provider-specific logic in adapters, review permissions separately and test provider-specific failure modes.

Each adapter's documentation must state supported resource types, permissions, scopes, rate limits, timeouts, retry rules, data classification, operations, health behaviour and known gaps. Do not pretend all providers support identical operations.

## Resource identity
Use a stable platform resource ID. Store provider, provider-native ID, canonical URL, resource type and owner separately. Detect duplicates and ambiguity. Do not merge uncertain identities automatically. Record aliases and provider transfers explicitly.

## Data domains
- Source data: owned by the external provider.
- Registry data: platform identity and configuration.
- Observations: provider facts collected at a point in time.
- Knowledge: summaries, decisions and inferences with provenance.
- Operations: tasks, workflow runs, approvals and audit events.

Generated summaries never replace source facts.

## Task boundary
The task engine creates an isolated context. It passes only approved resources, inputs and capabilities to an agent. Agents request actions through controlled adapters. They do not receive unrestricted provider credentials.

Lifecycle: validate request, resolve identity, evaluate policy, assess risk, obtain approval, execute, verify, record evidence and close or escalate.

## Storage
Start with versioned JSON schemas for portable configuration and interchange. Use SQLite for local operational state when persistence is required. Move to PostgreSQL only when concurrency, deployment or operational needs justify it.

Do not store the same authoritative fact in multiple places without a clear owner and reconciliation rule. Use migrations. Keep backups outside the primary storage failure domain.

## Interfaces and deployment
Start with a CLI and machine-readable output. Add a versioned API when another component needs a stable interface. Build a dashboard only after reliable data and a real use case exist.

Keep secrets, runtime state and user data outside source control. The core must not require GitHub Actions to operate.

## Extensibility
Add a provider by implementing its adapter contract, reusable conformance tests and provider-specific security tests. Add a module by defining its responsibility, owned data, public contract, permissions, health and failure behaviour. Do not build a plugin marketplace or dynamic code loader initially. Register trusted adapters explicitly.

## Storage and migration boundaries
The provider-neutral discovery registry is separate from the legacy GitHub registry. Do not merge or migrate them without a documented mapping, backup, dry run, collision analysis and explicit approval.

## Architecture decisions
Record significant choices in docs/decisions. Include context, decision, alternatives, consequences, security impact and revisit conditions. Prefer reversible choices until evidence supports a permanent commitment.


## Central control-plane extension

The hub acts as the portfolio control plane. Provider systems remain authoritative for source code and native workflow state.

Add these logical capabilities without splitting into services:
- **Portfolio registry:** stable hub resource IDs, provider-native IDs, aliases, connection references and scan state.
- **Project intelligence:** source-linked observations, dependency and architecture maps, health signals and freshness.
- **Context packet builder:** versioned, evidence-backed project context for new agents.
- **Agent access registry:** agent identity, runtime, capabilities and explicit resource/action grants.
- **Task/workflow engine:** exact targets, base revisions, approval, execution state, cancellation and verification.
- **Provider action adapters:** narrow read/write methods. Credentials stay outside agent context.
- **Audit/evidence ledger:** policy decisions, approvals, actions, outcomes and verification references.

A request must flow through trusted identity, task validation, resource resolution, deterministic policy, risk/approval, adapter execution, independent verification and audit. Agents must not call provider write APIs with broad credentials.

For multi-repository tasks, capture a base revision per target. Execute and verify each target independently. Do not claim atomicity across repositories. Stop on conflict and report partial completion.

The detailed boundaries and release gates are in [CENTRAL_HUB_MODEL.md](CENTRAL_HUB_MODEL.md).


## Portfolio workflow module

portfolio_workflows.py adds a local SQLite boundary for scan history, immutable source snapshots, scoped grants, revision-bound task records, proposal workspaces and approval/apply state. It does not replace orchestration.py or security_store.py. The task stores must be reconciled before a single user-facing task workflow is claimed.

Repository inspection reads a recursive Git tree and selected files at one immutable revision. It preserves provenance and unknowns. It does not execute remote code. The authenticated facade requires a trusted host authenticator. Low-level store methods are not an authentication boundary.

Provider writes remain behind an adapter callback. The callback must provide atomic compare-and-swap and idempotent recovery. No production GitHub write adapter is present.


## SQLite schema versioning

SecurityStore, OrchestrationStore, PortfolioWorkflowStore and the provider registry use SQLite `PRAGMA user_version` as a forward-compatibility guard. Existing version-0 databases are accepted by the current schema initializer and marked with the current version. A database with a newer version is rejected before schema initialization; the application must not silently downgrade or rewrite it. This guard is not a substitute for explicit, tested data migrations when a future schema changes.


## Task-state boundaries

The current code has two task domains, not one unified lifecycle:

- `PortfolioWorkflowStore.workflow_tasks` represents planning work over exact repository revisions. It owns proposal context, owner approval state and workflow audit.
- `OrchestrationStore.tasks` represents executable agent work. It owns execution scope, runtime deadline, action budget and action lifecycle.
- `SecurityStore` owns execution grants, signed approvals and execution audit.
- `PortfolioWorkflowStore.agent_grants` is a separate portfolio-analysis/draft capability grant; it is not a substitute for the execution grant in SecurityStore.

These records are not automatically mirrored or linked. Do not treat equal-looking task IDs as proof that two records represent the same work. The optional consistency audit detects dangling resource references and proposal revision drift, but it does not unify or migrate task state. A future bridge must define an explicit stable link, owner/agent/resource invariants, migration and recovery behaviour before execution is enabled.
