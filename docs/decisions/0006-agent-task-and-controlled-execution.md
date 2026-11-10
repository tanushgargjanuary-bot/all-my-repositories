# ADR 0006: Agent task contracts and controlled execution

## Status
Accepted

## Context
Agents need explicit identities, capabilities, task scope and bounded execution.
An agent's own claims cannot grant permission. A task must not expand an agent's
resource or action authority.

## Decision
Add a persistent agent registry and task lifecycle. Bind each task to one registered
agent, owner, resource allowlist, action allowlist, budget and deadline. Use the
existing durable authorizer for every adapter action. Require exact-request approval
unless the durable grant explicitly marks an action automatic.

Execution adapters are registered by the trusted host. They receive a bounded
execution context, not provider credentials. Require a source revision, idempotency
key and independent adapter verification.

## Alternatives
- Let agents call providers directly: rejected because it bypasses deterministic policy.
- Give each agent broad API tokens: rejected due to excessive blast radius.
- Use distributed services: deferred until single-host limits are measured.
- Claim hard thread timeouts: rejected because Python cannot safely kill arbitrary
  adapter code running in a thread.

## Consequences
The platform can register agents and manage bounded tasks. Execution remains disabled
until the host configures authentication, trusted resource routing, approval keys and
explicit adapters. SQLite locks are single-host only. Cross-store recovery needs further work.

## Security impact
No production provider adapter or credential is added. Authentication and key management
remain host responsibilities. Every action must pass the durable policy gate.
