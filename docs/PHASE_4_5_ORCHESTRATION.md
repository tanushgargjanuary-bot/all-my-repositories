# Phases 4 and 5 — Agent Registry, Task Management and Controlled Execution

## Phase 4: implemented foundations

- Agent registration stores provider, declared capabilities, action allowlist,
  resource allowlist, cost limit, runtime limit, concurrency limit and status.
- Only an authenticated principal with the owner role can register agents or create tasks.
- Tasks have objective, acceptance criteria, assigned agent, resource and action
  allowlists, cost limit, deadline, lifecycle state and optimistic version.
- Task creation rejects scope or budget beyond the registered agent.
- Cancellation requires the owner identity and expected task version.
- The task grant binds the durable authorizer to the assigned agent identity.

## Phase 5: controlled execution contract

- Execution requires an authenticated agent principal.
- Agent, task, action and resource scopes are checked before adapter execution.
- Resource revision is checked before the action.
- Durable policy authorisation and exact-request approval run before execution.
- Idempotency keys prevent duplicate execution.
- SQLite resource locks prevent concurrent actions on the same resource.
- Adapter results require independent verification.
- Successful and failed outcomes are written to the audit ledger.
- The adapter receives a deadline and cooperative cancellation signal.

## Critical trust boundaries

- Authentication is an injected host interface. No production identity provider is included.
- A caller must not construct a Principal from untrusted request fields. Only the trusted
  authentication adapter may return principals.
- The owner role and agent role must come from a verified identity provider.
- Knowledge creator names and agent IDs are not proof of identity.
- Agent capability declarations are policy inputs, not proof that an agent is safe.
- The host must populate resource classifications and provider routing from a trusted registry.
- Approval keys and owner approval issuance remain outside this package.
- No adapter receives raw provider credentials from an agent.

## Execution limitations

- No production GitHub, GitLab, filesystem or deployment adapter is enabled.
- The included execution contract is not an operating-system sandbox.
- Adapter deadlines are cooperative. Python cannot safely terminate a stuck adapter thread.
  Production adapters must enforce their own network and process timeouts.
- Cancellation cannot undo an external side effect already accepted by a provider.
- Resource locks are single-host SQLite locks. They do not coordinate multiple hosts.
- A crash can leave an action marked running. It must be reconciled by an operator; do not
  retry a possibly completed non-idempotent operation blindly.
- Idempotency is enforced by this store. A remote provider may need its own idempotency key.
- Result verification is adapter-defined and must use an independent read-after-write check.
- Task state, agent records and security grants use separate SQLite stores. Host startup,
  backup and recovery must keep these stores consistent.

## Not production-ready

Before enabling a real provider write adapter, implement and test:
- A production authentication integration with role mapping and session revocation.
- Protected secret storage, key rotation and approval issuance workflow.
- Process/container sandboxing for untrusted agent code.
- Durable lease expiry and recovery for abandoned resource locks.
- Schema migrations and cross-store transactional recovery.
- Per-agent concurrency enforcement across processes.
- Provider-side idempotency and independent read-after-write verification.
- Structured action payload schemas and output size limits.
- Security review and disposable-resource integration tests.

The initial release has no external provider write adapters. A successful unit test is
not permission to connect production credentials.
