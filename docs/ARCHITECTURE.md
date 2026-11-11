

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
