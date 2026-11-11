# Data Model and Storage Boundaries

This document explains the conceptual data domains. The current implementation is SQLite-based and local. It is not a complete enterprise data model or a promise of distributed consistency.

## 1. Data domains

### External source data
Facts owned by GitHub, the local filesystem or another provider. The platform does not become the authority for these facts.

### Resource registry
Stable internal identity and provider mapping. A resource should retain its platform identity when a provider display name or URL changes, where the provider exposes a stable native identifier.

### Observations
Time-bound facts collected from a provider. Observations include provenance, observation time, status and metadata. They are historical evidence, not automatically current truth.

### Project intelligence
Profiles and claims derived from observations. Claims need evidence references and explicit states such as observed, inferred, unknown or outdated.

### Knowledge
Owner or agent-authored decisions, investigations, lessons and failures. Knowledge should link to resources and evidence. Authorship fields are attribution, not authentication.

### Operations
Agents, tasks, grants, approvals, actions, locks, workflow results and audit events. These records are sensitive and must be protected.

## 2. Resource identity

A provider resource should be represented using:
- stable platform resource ID;
- provider slug;
- provider-native ID;
- resource type;
- canonical URI, where available;
- owner or namespace;
- current display name;
- classification;
- enabled/disabled state;
- creation and update timestamps.

Do not use a display name or URL alone as a permanent identity. Names and URLs can change. Do not merge ambiguous resources automatically.

The current provider-neutral registry uses provider and provider-native identity. Canonical URI collisions fail closed. The legacy GitHub registry remains separate.

## 3. Observation lifecycle

A discovery adapter collects data and produces a batch. The platform validates the adapter and batch contract. The registry persists the batch atomically. Observations are append-only.

A typical conceptual flow:

```text
Provider API / Local filesystem
          |
          v
      Adapter
          |
          v
   DiscoveryBatch
          |
          v
 Contract validation
          |
          v
 Provider registry
          |
          +----> Resource identity
          |
          +----> Observation history
                         |
                         v
                 Project profile
                         |
                         v
                Knowledge / portfolio
```

An adapter contract is not a sandbox. Review provider permissions and adapter side effects separately.

## 4. Completeness and freshness

A batch must distinguish complete from partial discovery. A partial scan means that unseen resources cannot safely be treated as deleted. A rate limit, page limit, timeout or permission failure must be visible.

Freshness is separate from completeness:
- complete scan: the provider scope was fully traversed;
- partial scan: the provider scope was not fully traversed;
- current observation: within the applicable freshness window;
- outdated observation: older than the freshness window;
- unknown: no sufficient observation exists.

A complete scan can still contain old observations if refresh has not run. An observation can be current for one field and stale for another if the source changes independently.

## 5. Classification

The platform uses data classification to guide access:
- public;
- internal;
- confidential;
- restricted.

Classification should be conservative. Private repository metadata is confidential. Local filesystem metadata is treated as confidential by default. Credentials and private keys are restricted and must not enter ordinary observation metadata.

## 6. Persistence

Current persistence uses separate SQLite files for distinct subsystems. Do not combine them casually.

- Provider-neutral registry: resource identity and observations.
- Legacy GitHub registry: older GitHub-specific records.
- Security store: grants, approvals and audit state.
- Orchestration store: agents, tasks, actions and locks.
- Intelligence store: evidence, knowledge and relationships.

The exact schema is defined in source and may evolve. Inspect the database initialisation code before writing migrations or external tools.

SQLite is a single-host storage choice. It does not provide distributed transactions across separate files or multi-host coordination.

## 7. Integrity and migration

- Use explicit schema versions.
- Reject unsupported future versions.
- Write migrations that are repeatable or have clear one-time semantics.
- Back up before migrations.
- Test migration from every supported prior version.
- Test rollback or define a forward-recovery strategy.
- Never silently drop or rewrite data.
- Keep provider registry and legacy registry separate until mapping and collision analysis are approved.

## 8. Provenance and trust

A hash can identify content but does not prove that content is truthful. A source URL can be malicious or later change. A timestamp can be incorrect if the source or host clock is wrong.

For important claims, retain:
- source;
- observation time;
- source revision or event ID;
- content hash;
- verification state;
- confidence and reasoning for inferences;
- freshness policy.

Treat external provider content as untrusted data, including repository descriptions, READMEs, issue text, pull request comments and workflow output.

## 9. Deletion and retention

Do not infer deletion from a partial scan. Deletion should require a complete scan of the same authorised scope, an explicit provider absence rule and a retention/grace policy. Prefer tombstones or archived state over destructive removal.

The current application does not provide general retention automation or a complete deletion workflow.


## Portfolio workflow records

PortfolioWorkflowStore uses a separate versioned SQLite database. It stores scan_runs/scan_items (identity label, status, page count, counts, warnings and stable IDs); repo_snapshots (provider/native identity, revision, observation, tree/facts and packet hash); agent_grants (agent, resource, actions, data classes, expiry and revocation); workflow_tasks (owner, agent, target-to-base-revision map, criteria, budget, deadline and version); proposals (task, resource, revision, patch digest, approval, expiry and apply/reconciliation state); and workflow_audit (append-only event rows with a hash chain).

This database is separate from the provider registry, security store, orchestration store and project-intelligence store. Do not assume cross-database transactions. The audit chain is tamper-evident, not immutable against privileged database access.
