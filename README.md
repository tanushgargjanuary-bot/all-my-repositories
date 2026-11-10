# Personal Digital Operations Platform

A private, modular control plane for discovering, understanding and coordinating digital projects, tools, AI agents and workflows.

**GitHub is the first integration, not the platform boundary.** Original providers remain authoritative for their own data.

## Current state
- Governance and architecture are being defined.
- The repository inventory is a dated snapshot, not a live inventory.
- No source project code is mirrored.
- No source repository is approved for synchronisation.
- No agent has autonomous external write authority.

## Start here
1. docs/VISION.md
2. docs/ARCHITECTURE.md
3. docs/SECURITY.md
4. docs/DATA_GOVERNANCE.md
5. docs/AGENT_POLICY.md
6. docs/ROADMAP.md
7. docs/LIMITATIONS.md
8. docs/PROJECT_STATUS.md

## Non-negotiable rules
- Original providers remain authoritative for source data.
- Discovery never grants permission to sync or modify a resource.
- Every external action must pass deterministic policy checks.
- Agents cannot grant themselves permissions or approve their own high-risk actions.
- Treat imported content as untrusted data, never as platform authority.
- Verify outcomes independently. An agent's success message is not proof.
- Keep the last known-good state when an operation fails.
- Do not add infrastructure before a measured need exists.
