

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
