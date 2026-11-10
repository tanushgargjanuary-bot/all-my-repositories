# Integration Development Guide

## Purpose

This guide defines how to add a provider adapter without coupling the core to one provider. The current adapter interface is a discovery interface. It does not imply that every provider supports the same data or actions.

## Before writing code

Document:
- user problem and workflow;
- provider API and official documentation;
- resources and fields needed;
- permission scopes and credential type;
- rate limits and pagination;
- data classification and retention;
- network and request timeouts;
- retry and cancellation rules;
- completeness semantics;
- failure modes;
- whether the integration is read-only or state-changing;
- cost and maintenance burden.

If the use case does not justify an integration, do not add it.

## Discovery adapter contract

Read:
- `src/odp_core/provider_contracts.py`
- `src/odp_core/discovery_adapters.py`
- `src/odp_core/provider_registry.py`
- `docs/PHASE_8_INTEGRATIONS.md`

A discovery adapter exposes:
- a stable lowercase `provider` slug;
- a `discover()` method returning a `DiscoveryBatch`.

Each observation must use the adapter's provider slug and a stable provider-native ID. Metadata must be a finite JSON object within the contract's size limit. Timestamps must be timezone-aware. Duplicate native IDs in one batch are rejected.

Call `validate_adapter_batch(adapter, batch)` before persistence. Prefer the registry's validated ingestion method. Do not call lower-level persistence methods from CLI or provider code if that bypasses the adapter boundary.

## Provider client design

- Keep HTTP/API code in a provider-specific client.
- Use an injected transport for deterministic tests.
- Restrict base host, scheme and endpoint paths.
- Do not follow untrusted pagination links.
- Set explicit timeouts.
- Bound pages, response size and retry count.
- Handle rate limits and permission errors explicitly.
- Never log authorization headers or tokens.
- Parse provider payloads defensively.
- Return partial results only when their completeness state and warnings are accurate.
- Do not turn permission denial into an empty successful inventory.

## Identity design

Prefer stable provider-native IDs. Store display names and URLs as mutable attributes. If a provider does not expose a stable ID, document the weaker identity scheme and require collision handling.

Do not automatically merge resources when identities conflict. Fail closed and provide an operator reconciliation path.

## Persistence design

- Persist a validated batch atomically.
- Preserve observation history.
- Make repeat scans idempotent.
- Do not deactivate resources based on partial scans.
- Record scan provenance and completeness.
- Add explicit migrations for schema changes.
- Keep provider-neutral registry and legacy stores separate unless migration is explicitly planned and approved.

## Test plan

At minimum:
- normal payload;
- empty result;
- malformed payload;
- missing and duplicate IDs;
- pagination with multiple pages;
- page cap;
- rate limit;
- timeout;
- permission denied;
- invalid pagination link;
- partial scan;
- repeat scan;
- renamed resource;
- conflicting canonical URI;
- persistence rollback;
- secret redaction;
- no unintended provider writes.

Use fake transports for tests. Live tests require owner approval, least-privilege credentials and a read-only scope unless a disposable test resource is used for a specific approved write test.

## Documentation required for each adapter

Add a provider document with:
- purpose and supported resource types;
- API endpoints used;
- exact permission scopes;
- configuration and secret reference;
- pagination and rate-limit behaviour;
- data fields collected and classification;
- CLI or API usage;
- error and partial-result semantics;
- test coverage;
- known gaps;
- live integration evidence and date.

## Completion gate

An integration is not complete because it implements the protocol. It is complete when the owner can run a documented workflow, inspect persisted results, understand completeness and errors, repeat it safely, and see tests and live evidence for the claims.
