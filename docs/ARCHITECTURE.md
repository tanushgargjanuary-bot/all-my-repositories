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
Each adapter declares a stable ID, provider, contract version, supported resource types and capabilities, required permissions, configuration schema, data classification, rate limits, timeouts, retry rules, health state, supported operations and known gaps.

Adapters translate provider data into platform contracts. Keep provider-specific fields in namespaced extension data. Do not pretend all providers support identical operations.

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
Add a provider by implementing its adapter contract and contract tests. Add a module by defining its responsibility, owned data, public contract, permissions, health and failure behaviour. Do not build a plugin marketplace or dynamic code loader initially. Register trusted adapters explicitly.

## Architecture decisions
Record significant choices in docs/decisions. Include context, decision, alternatives, consequences, security impact and revisit conditions. Prefer reversible choices until evidence supports a permanent commitment.
